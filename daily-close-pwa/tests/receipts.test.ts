import test from 'node:test';
import assert from 'node:assert/strict';
import {
  etbToSantimExact,
  formatEtbSantim,
  buildPosReceiptOffline,
  buildRepaymentReceiptOffline,
  getReceiptText,
} from '../src/receipts.ts';

test('etbToSantimExact calculates exact integer santim without float drift', () => {
  assert.equal(etbToSantimExact(100), 10000);
  assert.equal(etbToSantimExact(125.5), 12550);
  assert.equal(etbToSantimExact('126400.00'), 12640000);
  assert.equal(etbToSantimExact(19.99), 1999);
  assert.equal(etbToSantimExact(0.01), 1);
  assert.equal(etbToSantimExact('0.29'), 29);
  assert.equal(etbToSantimExact('0'), 0);
  assert.equal(etbToSantimExact('-50.25'), -5025);
  assert.equal(etbToSantimExact(''), 0);
});

test('formatEtbSantim produces deterministic comma-separated currency string', () => {
  assert.equal(formatEtbSantim(10000), '100.00');
  assert.equal(formatEtbSantim(12640000), '126,400.00');
  assert.equal(formatEtbSantim(29), '0.29');
  assert.equal(formatEtbSantim(1), '0.01');
  assert.equal(formatEtbSantim(0), '0.00');
  assert.equal(formatEtbSantim(-5000), '-50.00');
});

test('buildPosReceiptOffline generates valid bilingual receipt and ESC/POS lines', () => {
  const receipt = buildPosReceiptOffline({
    idempotencyKey: 'idemp-pos-001',
    shopName: 'Bole Fresh Mart',
    customerName: 'Abebe Kebede',
    items: [
      {
        productId: 'p1',
        sku: 'COFFEE-01',
        name: 'Harar Coffee 500g',
        quantity: 2,
        uom: 'pkg',
        unitPriceSantim: 42000,
      },
    ],
    tenders: [
      { paymentMethod: 'cash', amountSantim: 50000 },
      { paymentMethod: 'telebirr', amountSantim: 34000, reference: 'FT12345678' },
    ],
    discountSantim: 0,
    customerOpenBalanceAfterSantim: 120000,
    createdAt: new Date('2026-11-26T14:35:00+03:00'),
  });

  assert.equal(receipt.totalSantim, 84000); // 840.00 ETB
  assert.equal(receipt.receiptType, 'pos');
  assert.equal(receipt.customerName, 'Abebe Kebede');
  assert.equal(receipt.items.length, 1);
  assert.equal(receipt.tenders.length, 2);

  // Check bilingual text contains Ethiopian and Gregorian date + MOR non-fiscal compliance label
  const textBi = getReceiptText(receipt, 'bilingual');
  assert.match(textBi, /Bole Fresh Mart/);
  assert.match(textBi, /Harar Coffee 500g/);
  assert.match(textBi, /840\.00 ETB/);
  assert.match(textBi, /ዓ\.ም\./);
  assert.match(textBi, /Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt/);
  assert.match(textBi, /የውስጥ የሽያጭ መመዝገቢያ — የግብር \(MOR\) ደረሰኝ አይደለም/);
  assert.match(getReceiptText(receipt, 'en'), /Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt/);
  assert.match(getReceiptText(receipt, 'am'), /የውስጥ የሽያጭ መመዝገቢያ — የግብር \(MOR\) ደረሰኝ አይደለም/);
  const escposJoined = receipt.escposLines.map((l) => l.trim()).join(' ');
  assert.match(escposJoined, /Internal Commercial Slip/);
  assert.match(escposJoined, /Not an Official MOR Fiscal Tax Receipt/);

  // Check ESC/POS lines are 32 chars wide or pairs
  assert.ok(receipt.escposLines.length > 5);
  for (const line of receipt.escposLines) {
    assert.ok(line.length <= 32, `ESC/POS line too long (${line.length}): "${line}"`);
  }
});

test('buildRepaymentReceiptOffline tracks credit balance and payment method', () => {
  const receipt = buildRepaymentReceiptOffline({
    idempotencyKey: 'idemp-pay-002',
    shopName: 'Merkato Wholesaler',
    customerId: 'cust-1',
    customerName: 'Almaz Bakery',
    previousBalanceSantim: 150000, // 1,500 ETB
    amountPaidSantim: 50000,        // 500 ETB
    remainingBalanceSantim: 100000, // 1,000 ETB
    paymentMethod: 'telebirr',
    reference: 'TB987654321',
    createdAt: new Date('2026-11-26T15:00:00+03:00'),
  });

  assert.equal(receipt.receiptType, 'repayment');
  assert.equal(receipt.totalSantim, 50000);
  assert.equal(receipt.previousBalanceSantim, 150000);
  assert.equal(receipt.remainingBalanceSantim, 100000);

  const textAm = getReceiptText(receipt, 'am');
  assert.match(textAm, /የብድር ክፍያ ደረሰኝ/);
  assert.match(textAm, /500\.00 ብር/);
  assert.match(textAm, /1,000\.00 ብር/);
  assert.match(textAm, /የውስጥ የሽያጭ መመዝገቢያ — የግብር \(MOR\) ደረሰኝ አይደለም/);
  assert.match(getReceiptText(receipt, 'en'), /Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt/);
  assert.match(getReceiptText(receipt, 'bilingual'), /Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt/);
  const escposJoined = receipt.escposLines.map((l) => l.trim()).join(' ');
  assert.match(escposJoined, /Internal Commercial Slip/);
  assert.match(escposJoined, /Not an Official MOR Fiscal Tax Receipt/);
  for (const line of receipt.escposLines) {
    assert.ok(line.length <= 32, `ESC/POS line too long (${line.length}): "${line}"`);
  }
});
