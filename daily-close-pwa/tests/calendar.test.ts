import test from 'node:test';
import assert from 'node:assert/strict';
import {
  toEthiopian,
  toGregorian,
  formatEthiopian,
  formatBilingualDate,
  formatReceiptTimestamp,
  isEthiopianLeapYear,
} from '../src/calendar.ts';

test('Ethiopian Millennium anchor (Sep 12, 2007 -> Meskerem 1, 2000)', () => {
  const g = new Date(2007, 8, 12, 12, 0, 0); // Sep 12, 2007
  const eth = toEthiopian(g);
  assert.equal(eth.year, 2000);
  assert.equal(eth.month, 1);
  assert.equal(eth.day, 1);
  assert.equal(eth.monthNameAm, 'መስከረም');
  assert.equal(eth.formattedAm, 'መስከረም 1, 2000 ዓ.ም.');
  assert.equal(eth.formattedEn, 'Meskerem 1, 2000 E.C.');

  const back = toGregorian(2000, 1, 1);
  assert.equal(back.getFullYear(), 2007);
  assert.equal(back.getMonth(), 8);
  assert.equal(back.getDate(), 12);
});

test('Ethiopian leap year Pagume 6 (Sep 11, 2023 -> Pagume 6, 2015)', () => {
  assert.equal(isEthiopianLeapYear(2015), true);
  const g = new Date(2023, 8, 11, 12, 0, 0);
  const eth = toEthiopian(g);
  assert.equal(eth.year, 2015);
  assert.equal(eth.month, 13);
  assert.equal(eth.day, 6);
  assert.equal(eth.monthNameAm, 'ጳጉሜን');
});

test('Ethiopian non-leap year Pagume 5 (Sep 10, 2024 -> Pagume 5, 2016)', () => {
  assert.equal(isEthiopianLeapYear(2016), false);
  const g = new Date(2024, 8, 10, 12, 0, 0);
  const eth = toEthiopian(g);
  assert.equal(eth.year, 2016);
  assert.equal(eth.month, 13);
  assert.equal(eth.day, 5);

  const nextDay = new Date(2024, 8, 11, 12, 0, 0);
  const ethNext = toEthiopian(nextDay);
  assert.equal(ethNext.year, 2017);
  assert.equal(ethNext.month, 1);
  assert.equal(ethNext.day, 1);
});

test('Current date conversion (Nov 26, 2026 -> Hidar 17, 2019)', () => {
  const g = new Date(2026, 10, 26, 10, 0, 0);
  const eth = toEthiopian(g);
  assert.equal(eth.year, 2019);
  assert.equal(eth.month, 3);
  assert.equal(eth.day, 17);
  assert.equal(eth.monthNameAm, 'ኅዳር');
  assert.equal(formatEthiopian(g, 'am'), 'ኅዳር 17, 2019 ዓ.ም.');
  assert.equal(formatEthiopian(g, 'en'), 'Hidar 17, 2019 E.C.');
  assert.equal(formatBilingualDate(g), 'ኅዳር 17, 2019 ዓ.ም. (Nov 26, 2026)');
});

test('formatReceiptTimestamp produces valid compact bilingual format', () => {
  const g = new Date(2026, 10, 26, 14, 35, 0);
  const ts = formatReceiptTimestamp(g);
  assert.match(ts, /^17\/03\/2019 ዓ\.ም\. 14:35 \(26\/11\/2026\)$/);
});

test('Roundtrip conversion for 30 consecutive years (2000 to 2030)', () => {
  const cur = new Date(2000, 0, 1, 12, 0, 0);
  const end = new Date(2030, 11, 31, 12, 0, 0);
  while (cur <= end) {
    const eth = toEthiopian(cur);
    const back = toGregorian(eth.year, eth.month, eth.day);
    assert.equal(
      back.getDate(),
      cur.getDate(),
      `Day mismatch on ${cur.toISOString()} vs ${back.toISOString()}`
    );
    assert.equal(
      back.getMonth(),
      cur.getMonth(),
      `Month mismatch on ${cur.toISOString()} vs ${back.toISOString()}`
    );
    assert.equal(
      back.getFullYear(),
      cur.getFullYear(),
      `Year mismatch on ${cur.toISOString()} vs ${back.toISOString()}`
    );
    cur.setDate(cur.getDate() + 1);
  }
});
