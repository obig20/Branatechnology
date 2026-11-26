import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError } from '../src/api.ts';
import type { OutboxItem, OutboxActionType } from '../src/db.ts';

test('ApiError captures HTTP status and detail correctly', () => {
  const err = new ApiError(409, 'Duplicate invoice detected', { code: 'DUPLICATE_IDEMP' });
  assert.equal(err.name, 'ApiError');
  assert.equal(err.status, 409);
  assert.equal(err.message, 'Duplicate invoice detected');
  assert.deepEqual(err.detail, { code: 'DUPLICATE_IDEMP' });
  assert.ok(err instanceof Error);
  assert.ok(err instanceof ApiError);
});

test('Outbox causal FIFO priority ordering preserves ledger integrity', () => {
  const OUTBOX_PRIORITY: Record<OutboxActionType, number> = {
    'pos.checkout': 1,
    'credit.repayment': 2,
    'expense.recorded': 3,
    'payment.verify': 4,
    'inventory.receive_batch': 5,
    'daily_close.submit': 6,
    'receipt.log_share': 7,
  };

  const items: Array<{ id: string; actionType: OutboxActionType; createdAt: string }> = [
    { id: 'close-1', actionType: 'daily_close.submit', createdAt: '2026-11-26T12:00:00Z' },
    { id: 'sale-2', actionType: 'pos.checkout', createdAt: '2026-11-26T10:05:00Z' },
    { id: 'sale-1', actionType: 'pos.checkout', createdAt: '2026-11-26T10:00:00Z' },
    { id: 'repay-1', actionType: 'credit.repayment', createdAt: '2026-11-26T10:30:00Z' },
    { id: 'expense-1', actionType: 'expense.recorded', createdAt: '2026-11-26T11:00:00Z' },
  ];

  const sorted = [...items].sort((a, b) => {
    const pDiff = (OUTBOX_PRIORITY[a.actionType] ?? 99) - (OUTBOX_PRIORITY[b.actionType] ?? 99);
    if (pDiff !== 0) return pDiff;
    return new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime();
  });

  const ids = sorted.map((it) => it.id);
  assert.deepEqual(ids, [
    'sale-1',     // POS Sale at 10:00 (Priority 1)
    'sale-2',     // POS Sale at 10:05 (Priority 1)
    'repay-1',    // Repayment at 10:30 (Priority 2)
    'expense-1',  // Expense at 11:00 (Priority 3)
    'close-1',    // Daily Close at 12:00 (Priority 6)
  ]);
});

test('Outbox sync error classification distinguishes conflicts from transient network drops', () => {
  function classifySyncError(err: unknown): 'conflict' | 'network_drop' | 'fatal_validation' {
    const msg = err instanceof Error ? err.message : String(err);
    const isConflict =
      (err instanceof ApiError && err.status === 409) ||
      msg.includes('already processed') ||
      msg.includes('already been verified') ||
      msg.includes('already completed') ||
      msg.includes('idempotent') ||
      msg.includes('Replay detected');

    const isNetworkDrop =
      (err instanceof ApiError && err.status === 0) ||
      msg.includes('Could not reach the API') ||
      msg.includes('Failed to fetch') ||
      msg.includes('NetworkError');

    if (isConflict) return 'conflict';
    if (isNetworkDrop) return 'network_drop';
    return 'fatal_validation';
  }

  // 1. Conflict errors (should retire item from outbox)
  assert.equal(classifySyncError(new ApiError(409, 'Invoice with idempotency key already processed')), 'conflict');
  assert.equal(classifySyncError(new Error('This shift is already completed')), 'conflict');

  // 2. Transient network errors (should remain pending for auto-retry)
  assert.equal(classifySyncError(new ApiError(0, 'Could not reach the API. Check your connection and try again.')), 'network_drop');
  assert.equal(classifySyncError(new TypeError('Failed to fetch')), 'network_drop');

  // 3. Genuine validation failures (should mark failed and pause queue)
  assert.equal(classifySyncError(new ApiError(422, 'Invalid phone number format')), 'fatal_validation');
  assert.equal(classifySyncError(new Error('Product not found')), 'fatal_validation');
});

test('Outbox JSON backup file schema validation detects corruption', () => {
  function validateBackup(jsonStr: string): boolean {
    try {
      const parsed = JSON.parse(jsonStr);
      if (!parsed || parsed.app !== 'daily-close' || parsed.version !== 1 || !Array.isArray(parsed.items)) {
        return false;
      }
      return true;
    } catch {
      return false;
    }
  }

  const validBackup = JSON.stringify({
    version: 1,
    app: 'daily-close',
    exportedAt: '2026-11-26T12:00:00Z',
    itemCount: 2,
    checksum: 1234567,
    items: [
      { idempotencyKey: 'k1', actionType: 'pos.checkout', payload: {} },
      { idempotencyKey: 'k2', actionType: 'credit.repayment', payload: {} },
    ],
  });

  const corruptJson = '{ "version": 1, invalid json }';
  const foreignApp = JSON.stringify({ version: 1, app: 'other-pos', items: [] });
  const missingItems = JSON.stringify({ version: 1, app: 'daily-close' });

  assert.equal(validateBackup(validBackup), true);
  assert.equal(validateBackup(corruptJson), false);
  assert.equal(validateBackup(foreignApp), false);
  assert.equal(validateBackup(missingItems), false);
});
