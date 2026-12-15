import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError } from '../src/lib/api.ts';
import type { OutboxOperation, UsedReferenceRecord } from '../src/lib/offline/database.ts';
import { findDuplicateDigitalReference, parseDigitalReceipt } from '../src/lib/offline/receipt-parser.ts';
import { runSyncOutbox } from '../src/lib/offline/sync.ts';

test('parseDigitalReceipt parses Telebirr, CBE, and BOA QR URLs and SMS slips', () => {
  const tbSms =
    'You have received ETB 850.00 from Tigist Alemu (0911456789). Transaction ID: BTL99887766.';
  const pTb = parseDigitalReceipt(tbSms);
  assert.ok(pTb);
  assert.equal(pTb.provider, 'telebirr');
  assert.equal(pTb.reference, 'BTL99887766');
  assert.equal(pTb.amountEtb, 850);
  assert.equal(pTb.hasFullSmsSlip, true);

  const cbeQr = 'https://apps.cbe.com.et:100/?id=FT26333ABCD9';
  const pCbe = parseDigitalReceipt(cbeQr);
  assert.ok(pCbe);
  assert.equal(pCbe.provider, 'cbe');
  assert.equal(pCbe.reference, 'FT26333ABCD9');
  assert.equal(pCbe.receiptUrl, cbeQr);
  assert.equal(pCbe.hasFullSmsSlip, false);

  const boaQr = 'https://cs.bankofabyssinia.com/slip/?trx=FT26111BOA88';
  const pBoaQr = parseDigitalReceipt(boaQr);
  assert.ok(pBoaQr);
  assert.equal(pBoaQr.provider, 'boa');
  assert.equal(pBoaQr.reference, 'FT26111BOA88');

  const boaSms =
    'Dear Customer, your Bank of Abyssinia account has been credited with ETB 1,450.50. Ref: BOA77889900.';
  const pBoaSms = parseDigitalReceipt(boaSms);
  assert.ok(pBoaSms);
  assert.equal(pBoaSms.provider, 'boa');
  assert.equal(pBoaSms.reference, 'BOA77889900');
  assert.equal(pBoaSms.amountEtb, 1450.5);
  assert.equal(pBoaSms.hasFullSmsSlip, true);
});

test('findDuplicateDigitalReference blocks reused QR/SMS references offline', () => {
  const used: UsedReferenceRecord[] = [
    {
      reference: 'FT26333ABCD9',
      provider: 'cbe',
      operationId: 'op-1',
      status: 'pending_verification',
      createdAt: '2026-12-13T10:00:00Z',
      updatedAt: '2026-12-13T10:00:00Z',
    },
  ];

  // Exact bare reference match (case-insensitive)
  const dup1 = findDuplicateDigitalReference('ft26333abcd9', used);
  assert.ok(dup1);
  assert.equal(dup1.reference, 'FT26333ABCD9');

  // Reused inside a full QR URL
  const dup2 = findDuplicateDigitalReference('https://apps.cbe.com.et:100/?id=FT26333ABCD9', used);
  assert.ok(dup2);
  assert.equal(dup2.reference, 'FT26333ABCD9');

  // Fresh reference passes
  const fresh = findDuplicateDigitalReference('BOA11223344', used, 'boa');
  assert.equal(fresh, null);
});

test('runSyncOutbox replays offline pending_verification checkout and reconciles L2 verification', async () => {
  const queue: OutboxOperation[] = [
    {
      id: 'op-offline-pos-1',
      kind: 'checkout',
      idempotencyKey: 'dc-offline-1',
      createdAt: '2026-12-13T10:00:00Z',
      status: 'pending',
      payload: {
        idempotencyKey: 'dc-offline-1',
        items: [{ productId: 'prod-1', quantity: 1 }],
        tenders: [
          { paymentMethod: 'boa', amount: 500, reference: 'BOA77889900', pendingVerification: true },
        ],
      },
      pendingVerifications: [
        {
          paymentMethod: 'boa',
          reference: 'BOA77889900',
          rawText: 'Bank of Abyssinia credited ETB 500.00 Ref: BOA77889900',
          expectedAmountEtb: 500,
          status: 'pending_verification',
        },
      ],
    },
  ];
  const refUpdates: Array<{ ref: string; status?: string; paymentLineId?: string }> = [];
  const calls: string[] = [];

  const result = await runSyncOutbox({
    isOnline: () => true,
    getOutbox: async () => queue.map((o) => ({ ...o })),
    updateOutbox: async (op) => {
      const idx = queue.findIndex((item) => item.id === op.id);
      if (idx >= 0) queue[idx] = op;
    },
    recordUsedDigitalReferences: async () => {},
    updateUsedDigitalReference: async (ref, updates) => {
      refUpdates.push({ ref, status: updates.status, paymentLineId: updates.paymentLineId });
    },
    request: async <T>(path: string): Promise<T> => {
      calls.push(path);
      if (path === '/api/v1/pos/checkout') {
        return {
          ok: true,
          invoiceId: 'inv-1',
          paymentLines: [
            { paymentLineId: 'pl-boa-1', paymentMethod: 'boa', reference: 'BOA77889900', evidenceLevel: 'L4', amountEtb: 500 },
          ],
        } as T;
      }
      if (path === '/api/v1/payments/verify-digital') {
        return {
          paymentLineId: 'pl-boa-1',
          provider: 'boa',
          reference: 'BOA77889900',
          evidenceLevel: 'L2',
        } as T;
      }
      throw new Error(`Unexpected path ${path}`);
    },
  });

  assert.equal(result.synced, 1);
  assert.equal(result.remaining, 0);
  assert.equal(result.pendingVerification, 0);
  assert.deepEqual(calls, ['/api/v1/pos/checkout', '/api/v1/payments/verify-digital']);
  assert.equal(queue[0].status, 'synced');
  assert.equal(queue[0].pendingVerifications?.[0].status, 'verified');
  assert.equal(queue[0].pendingVerifications?.[0].evidenceLevel, 'L2');
  assert.deepEqual(refUpdates, [{ ref: 'BOA77889900', status: 'verified', paymentLineId: 'pl-boa-1' }]);
});

test('runSyncOutbox marks duplicate 409 conflict without losing local duplicate block', async () => {
  const queue: OutboxOperation[] = [
    {
      id: 'op-offline-repay-dup',
      kind: 'repayment',
      idempotencyKey: 'repay-dup-1',
      createdAt: '2026-12-13T10:05:00Z',
      status: 'pending',
      payload: {
        idempotencyKey: 'repay-dup-1',
        shopId: 'shop-1',
        amount: 250,
        paymentMethod: 'telebirr',
        reference: 'TB11223344',
        pendingVerification: true,
      },
      pendingVerifications: [
        {
          paymentMethod: 'telebirr',
          reference: 'TB11223344',
          rawText: 'TB11223344',
          expectedAmountEtb: 250,
          status: 'pending_verification',
        },
      ],
    },
  ];
  const refUpdates: Array<{ ref: string; status?: string }> = [];

  const result = await runSyncOutbox({
    isOnline: () => true,
    getOutbox: async () => queue.map((o) => ({ ...o })),
    updateOutbox: async (op) => {
      const idx = queue.findIndex((item) => item.id === op.id);
      if (idx >= 0) queue[idx] = op;
    },
    recordUsedDigitalReferences: async () => {},
    updateUsedDigitalReference: async (ref, updates) => {
      refUpdates.push({ ref, status: updates.status });
    },
    request: async () => {
      throw new ApiError("Digital transaction reference 'TB11223344' has already been verified", 409);
    },
  });

  assert.equal(result.synced, 0);
  assert.equal(result.remaining, 1);
  assert.equal(queue[0].status, 'error');
  assert.match(queue[0].error ?? '', /already been verified/i);
  assert.deepEqual(refUpdates, [{ ref: 'TB11223344', status: 'duplicate_blocked' }]);
});
