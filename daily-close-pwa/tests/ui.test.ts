import test from 'node:test';
import assert from 'node:assert/strict';
import { esc, money, message, icon } from '../src/ui.ts';

test('esc sanitizes dangerous HTML characters to prevent XSS', () => {
  assert.equal(esc('<script>alert("xss")</script>'), '&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;');
  assert.equal(esc("John's Shop & Cafe"), 'John&#039;s Shop &amp; Cafe');
  assert.equal(esc(null), '');
  assert.equal(esc(undefined), '');
  assert.equal(esc(1234), '1234');
});

test('money formats numeric values into standard ETB strings', () => {
  assert.equal(money(1250.5), '1,250.50 ETB');
  assert.equal(money(0), '0.00 ETB');
  assert.equal(money(54321), '54,321.00 ETB');
  assert.equal(money(NaN), '0.00 ETB');
});

test('message extracts error strings gracefully', () => {
  assert.equal(message(new Error('Network timeout')), 'Network timeout');
  assert.equal(message('Plain string'), 'Please try again.');
  assert.equal(message(null), 'Please try again.');
});

test('icon returns valid SVG paths for known icons', () => {
  const homeSvg = icon('home');
  assert.match(homeSvg, /<svg class="icon"/);
  assert.match(homeSvg, /<path d=/);

  const cartSvg = icon('cart');
  assert.match(cartSvg, /<circle/);
});
