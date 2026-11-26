import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeEthiopianPhone } from '../src/printer.ts';

test('normalizeEthiopianPhone handles standard 09 and 07 prefixes', () => {
  assert.equal(normalizeEthiopianPhone('0911234567'), '251911234567');
  assert.equal(normalizeEthiopianPhone('0711234567'), '251711234567');
});

test('normalizeEthiopianPhone handles international +251 and 251 formats with spaces and dashes', () => {
  assert.equal(normalizeEthiopianPhone('+251 911 234 567'), '251911234567');
  assert.equal(normalizeEthiopianPhone('251-911-234567'), '251911234567');
  assert.equal(normalizeEthiopianPhone('+251711234567'), '251711234567');
});

test('normalizeEthiopianPhone handles 9-digit short local numbers', () => {
  assert.equal(normalizeEthiopianPhone('911234567'), '251911234567');
  assert.equal(normalizeEthiopianPhone('711234567'), '251711234567');
});

test('normalizeEthiopianPhone returns null on empty or null inputs', () => {
  assert.equal(normalizeEthiopianPhone(null), null);
  assert.equal(normalizeEthiopianPhone(''), null);
  assert.equal(normalizeEthiopianPhone('   '), null);
});
