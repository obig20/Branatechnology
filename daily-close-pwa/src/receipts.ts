/**
 * daily-close-pwa/src/receipts.ts
 *
 * Offline-capable Bilingual (Amharic & English) Receipt Generator.
 * Mirrors backend formatting rules identically using integer santim arithmetic
 * (never floating-point currency math) and Africa/Addis_Ababa (EAT) timestamps.
 */

import type { POSReceiptResponse, RepaymentReceiptResponse } from './api';
import { formatReceiptTimestamp } from './calendar.ts';

export type ReceiptLanguage = 'bilingual' | 'am' | 'en';
export type ReceiptType = 'pos' | 'repayment';

export type ReceiptLineItem = {
  productId: string;
  sku: string;
  name: string;
  quantity: number;
  uom: string;
  unitPriceSantim: number;
  subtotalSantim: number;
};

export type ReceiptTenderLine = {
  method: string;
  labelEn: string;
  labelAm: string;
  amountSantim: number;
  reference: string | null;
  evidenceLevel: string | null;
  statusLabelEn: string;
  statusLabelAm: string;
};

export type ReceiptAllocationLine = {
  invoiceId: string;
  invoiceNumber: string;
  allocatedSantim: number;
  remainingSantim: number;
  state: string;
};

export type BilingualReceipt = {
  id: string; // invoiceId or repaymentId (or idempotencyKey fallback when offline)
  idempotencyKey: string;
  receiptType: ReceiptType;
  resourceId: string | null; // Server UUID once synced; null while queued offline
  receiptNumber: string;
  createdAtIso: string;
  dateTimeEatFormatted: string;
  isOfflineGenerated: boolean;
  shopName: string;
  shopPhone: string | null;
  shopTin: string | null;
  customerId: string | null;
  customerName: string;
  customerPhone: string | null;
  // POS specific
  items: ReceiptLineItem[];
  subtotalSantim: number;
  discountSantim: number;
  totalSantim: number;
  tenders: ReceiptTenderLine[];
  creditAddedSantim: number;
  invoiceRemainingSantim: number;
  customerOpenBalanceSantim: number;
  // Repayment specific
  previousBalanceSantim: number;
  amountPaidSantim: number;
  remainingBalanceSantim: number;
  paymentMethod: string;
  reference: string | null;
  evidenceLevel: string | null;
  notes: string | null;
  allocations: ReceiptAllocationLine[];
  // Formatted texts & 58mm thermal lines
  textBilingual: string;
  textAm: string;
  textEn: string;
  escposLines: string[];
};

const ESCPOS_MAX_COLS = 32;

export const NON_FISCAL_DISCLAIMER_EN = 'Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt';
export const NON_FISCAL_DISCLAIMER_AM = 'የውስጥ የሽያጭ መመዝገቢያ — የግብር (MOR) ደረሰኝ አይደለም';
const NON_FISCAL_ESCPOS_LINES = [
  'Internal Commercial Slip -',
  'Not an Official MOR Fiscal',
  'Tax Receipt',
];

/** Convert exact ETB input cleanly to integer santim (without binary float drift). */
export function etbToSantimExact(etb: number | string): number {
  const str = String(etb ?? '0').trim();
  if (!str) return 0;
  const neg = str.startsWith('-');
  const unsigned = neg ? str.slice(1) : str;
  const [wholePart = '0', fracPart = ''] = unsigned.split('.');
  const cleanWhole = wholePart.replace(/[^\d]/g, '') || '0';
  const cleanFrac = (fracPart.replace(/[^\d]/g, '') + '00').slice(0, 2);
  const santim = parseInt(cleanWhole, 10) * 100 + parseInt(cleanFrac, 10);
  if (!Number.isFinite(santim)) return 0;
  return neg ? -santim : santim;
}

/** Deterministic comma-grouped ETB string from integer santim. */
export function formatEtbSantim(santim: number): string {
  const val = Math.trunc(santim);
  const sign = val < 0 ? '-' : '';
  const absVal = Math.abs(val);
  const birr = Math.trunc(absVal / 100);
  const cents = absVal % 100;
  return `${sign}${birr.toLocaleString('en-US')}.${String(cents).padStart(2, '0')}`;
}

export function formatEatDateTime(dateInput?: string | Date): { iso: string; formatted: string } {
  const dt = dateInput ? new Date(dateInput) : new Date();
  const validDt = Number.isNaN(dt.getTime()) ? new Date() : dt;
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Africa/Addis_Ababa',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).formatToParts(validDt);
    const get = (t: string) => parts.find((p) => p.type === t)?.value || '00';
    const hour = get('hour') === '24' ? '00' : get('hour');
    const dateStr = `${get('year')}-${get('month')}-${get('day')}`;
    const hm = `${hour}:${get('minute')}`;
    return {
      iso: `${dateStr}T${hm}:${get('second')}+03:00`,
      formatted: `${dateStr} ${hm} EAT`,
    };
  } catch {
    const eatMs = validDt.getTime() + 3 * 3600 * 1000;
    const eat = new Date(eatMs);
    const yyyy = eat.getUTCFullYear();
    const mm = String(eat.getUTCMonth() + 1).padStart(2, '0');
    const dd = String(eat.getUTCDate()).padStart(2, '0');
    const hh = String(eat.getUTCHours()).padStart(2, '0');
    const mi = String(eat.getUTCMinutes()).padStart(2, '0');
    const ss = String(eat.getUTCSeconds()).padStart(2, '0');
    return {
      iso: `${yyyy}-${mm}-${dd}T${hh}:${mi}:${ss}+03:00`,
      formatted: `${yyyy}-${mm}-${dd} ${hh}:${mi} EAT`,
    };
  }
}

function sanitizeAscii(text: string, fallback = ''): string {
  const cleaned = (text || '')
    .split('')
    .map((ch) => {
      const code = ch.charCodeAt(0);
      return code >= 32 && code <= 126 ? ch : ' ';
    })
    .join('')
    .replace(/\s+/g, ' ')
    .trim();
  return cleaned || fallback;
}

function fmtPair32(left: string, right: string): string[] {
  const l = sanitizeAscii(left, 'Item');
  const r = sanitizeAscii(right);
  if (l.length + 1 + r.length <= ESCPOS_MAX_COLS) {
    const spaces = ESCPOS_MAX_COLS - l.length - r.length;
    return [`${l}${' '.repeat(spaces)}${r}`];
  }
  const lines: string[] = [];
  for (let i = 0; i < l.length; i += ESCPOS_MAX_COLS) {
    lines.push(l.slice(i, i + ESCPOS_MAX_COLS));
  }
  if (r) {
    lines.push(r.padStart(ESCPOS_MAX_COLS, ' ').slice(0, ESCPOS_MAX_COLS));
  }
  return lines;
}

function center32(text: string): string {
  const clean = sanitizeAscii(text, 'Daily Close').slice(0, ESCPOS_MAX_COLS);
  const padTotal = Math.max(0, ESCPOS_MAX_COLS - clean.length);
  const leftPad = Math.floor(padTotal / 2);
  const rightPad = padTotal - leftPad;
  return `${' '.repeat(leftPad)}${clean}${' '.repeat(rightPad)}`.slice(0, ESCPOS_MAX_COLS);
}

function resolveTenderLabels(method: string, evidenceLevel: string | null): {
  method: string;
  labelEn: string;
  labelAm: string;
  statusLabelEn: string;
  statusLabelAm: string;
} {
  const m = method.trim().toLowerCase();
  if (m === 'telebirr' || m === 'tb') {
    const ev = (evidenceLevel || 'L4').toUpperCase();
    return {
      method: 'telebirr',
      labelEn: 'Telebirr',
      labelAm: 'ቴሌብር',
      statusLabelEn: ev === 'L2' ? 'L2 Verified' : 'L4 Unverified',
      statusLabelAm: ev === 'L2' ? 'L2 የተረጋገጠ' : 'L4 ያልተረጋገጠ',
    };
  }
  if (m === 'cbe' || m === 'cbe_birr' || m === 'cbebirr') {
    const ev = (evidenceLevel || 'L4').toUpperCase();
    return {
      method: 'cbe',
      labelEn: 'CBE Birr',
      labelAm: 'ሲቢኢ ብር',
      statusLabelEn: ev === 'L2' ? 'L2 Verified' : 'L4 Unverified',
      statusLabelAm: ev === 'L2' ? 'L2 የተረጋገጠ' : 'L4 ያልተረጋገጠ',
    };
  }
  if (m === 'credit') {
    return {
      method: 'credit',
      labelEn: 'Credit Added',
      labelAm: 'ብድር ተጨምሯል',
      statusLabelEn: 'Credit Tab',
      statusLabelAm: 'በብድር',
    };
  }
  if (m === 'cash') {
    return {
      method: 'cash',
      labelEn: 'Cash',
      labelAm: 'ጥሬ ገንዘብ',
      statusLabelEn: 'L3 Cash',
      statusLabelAm: 'L3 ጥሬ ገንዘብ',
    };
  }
  const title = m.charAt(0).toUpperCase() + m.slice(1);
  return {
    method: m,
    labelEn: title,
    labelAm: title,
    statusLabelEn: evidenceLevel ? `${evidenceLevel} ${title}` : title,
    statusLabelAm: evidenceLevel ? `${evidenceLevel} ${title}` : title,
  };
}

export function getReceiptText(receipt: BilingualReceipt, lang: ReceiptLanguage): string {
  if (lang === 'am') return receipt.textAm;
  if (lang === 'en') return receipt.textEn;
  return receipt.textBilingual;
}

export function buildPosReceiptOffline(params: {
  idempotencyKey: string;
  invoiceId?: string | null;
  receiptNumber?: string | null;
  shopName: string;
  shopPhone?: string | null;
  shopTin?: string | null;
  customerId?: string | null;
  customerName: string;
  customerPhone?: string | null;
  items: { productId: string; sku: string; name: string; quantity: number; uom?: string; unitPriceSantim: number }[];
  discountSantim?: number;
  tenders: { paymentMethod: string; amountSantim: number; reference?: string | null }[];
  customerOpenBalanceAfterSantim: number;
  createdAt?: string | Date;
  isOfflineGenerated?: boolean;
}): BilingualReceipt {
  const { iso, formatted } = formatEatDateTime(params.createdAt);
  const receiptTimestamp = formatReceiptTimestamp(iso);
  const receiptNumber = params.receiptNumber || `POS-OFF-${params.idempotencyKey.slice(0, 6).toUpperCase()}`;
  const items: ReceiptLineItem[] = params.items.map((it) => ({
    productId: it.productId,
    sku: it.sku,
    name: it.name,
    quantity: it.quantity,
    uom: it.uom || 'unit',
    unitPriceSantim: Math.trunc(it.unitPriceSantim),
    subtotalSantim: Math.trunc(it.quantity * it.unitPriceSantim),
  }));

  const subtotalSantim = items.reduce((sum, it) => sum + it.subtotalSantim, 0);
  const discountSantim = Math.trunc(params.discountSantim || 0);
  const totalSantim = Math.max(0, subtotalSantim - discountSantim);

  let creditAddedSantim = 0;
  const tenders: ReceiptTenderLine[] = params.tenders
    .filter((t) => t.amountSantim > 0)
    .map((t) => {
      const m = t.paymentMethod.trim().toLowerCase();
      const ref = t.reference?.trim() || null;
      let ev: string | null = null;
      if (m === 'cash') ev = 'L3';
      else if (m === 'credit') {
        ev = null;
        creditAddedSantim += Math.trunc(t.amountSantim);
      } else {
        ev = ref ? 'L2' : 'L4';
      }
      const meta = resolveTenderLabels(m, ev);
      return {
        method: meta.method,
        labelEn: meta.labelEn,
        labelAm: meta.labelAm,
        amountSantim: Math.trunc(t.amountSantim),
        reference: ref,
        evidenceLevel: ev,
        statusLabelEn: meta.statusLabelEn,
        statusLabelAm: meta.statusLabelAm,
      };
    });

  const metaEn = [...(params.shopTin ? [`TIN: ${params.shopTin}`] : []), ...(params.shopPhone ? [`Tel: ${params.shopPhone}`] : [])];
  const metaAm = [...(params.shopTin ? [`TIN: ${params.shopTin}`] : []), ...(params.shopPhone ? [`ስልክ: ${params.shopPhone}`] : [])];
  const metaBi = [...(params.shopTin ? [`TIN: ${params.shopTin}`] : []), ...(params.shopPhone ? [`ስልክ / Tel: ${params.shopPhone}`] : [])];

  const biLines: string[] = [
    `🧾 ${params.shopName}`,
    ...metaBi,
    '━━━━━━━━━━━━━━━━━━━━',
    `ደረሰኝ / Receipt: ${receiptNumber}`,
    `ቀን / Date: ${receiptTimestamp}`,
    `ደንበኛ / Customer: ${params.customerName}`,
    '────────────────────',
    'እቃዎች / Items:',
  ];
  const enLines: string[] = [
    params.shopName,
    ...metaEn,
    '--------------------',
    `Receipt: ${receiptNumber}`,
    `Date: ${receiptTimestamp}`,
    `Customer: ${params.customerName}`,
    '--------------------',
    'Items:',
  ];
  const amLines: string[] = [
    `🧾 ${params.shopName}`,
    ...metaAm,
    '━━━━━━━━━━━━━━━━━━━━',
    `የደረሰኝ ቁጥር: ${receiptNumber}`,
    `ቀን እና ሰዓት: ${receiptTimestamp}`,
    `ደንበኛ: ${params.customerName}`,
    '────────────────────',
    'የተሸጡ እቃዎች:',
  ];
  const escpos: string[] = [
    center32(params.shopName),
    ...(params.shopTin ? [center32(`TIN: ${params.shopTin}`)] : []),
    ...(params.shopPhone ? [center32(`Tel: ${params.shopPhone}`)] : []),
    '-'.repeat(ESCPOS_MAX_COLS),
    ...fmtPair32('Receipt:', receiptNumber),
    ...fmtPair32('Date:', receiptTimestamp),
    ...fmtPair32('Cust:', sanitizeAscii(params.customerName, 'Customer')),
    '-'.repeat(ESCPOS_MAX_COLS),
  ];

  for (const item of items) {
    const uStr = formatEtbSantim(item.unitPriceSantim);
    const sStr = formatEtbSantim(item.subtotalSantim);
    biLines.push(`• ${item.name}\n  ${item.quantity} ${item.uom} x ${uStr} = ${sStr} ETB`);
    enLines.push(`- ${item.name}: ${item.quantity} ${item.uom} x ${uStr} = ${sStr} ETB`);
    amLines.push(`• ${item.name}\n  ${item.quantity} ${item.uom} x ${uStr} = ${sStr} ብር`);
    escpos.push(sanitizeAscii(item.name, item.sku).slice(0, ESCPOS_MAX_COLS));
    escpos.push(...fmtPair32(`  ${item.quantity}x${uStr}`, sStr));
  }

  biLines.push('────────────────────');
  enLines.push('--------------------');
  amLines.push('────────────────────');
  escpos.push('-'.repeat(ESCPOS_MAX_COLS));

  if (discountSantim > 0) {
    const subStr = formatEtbSantim(subtotalSantim);
    const discStr = formatEtbSantim(discountSantim);
    biLines.push(`ንዑስ ድምር / Subtotal: ${subStr} ETB`, `ቅናሽ / Discount: -${discStr} ETB`);
    enLines.push(`Subtotal: ${subStr} ETB`, `Discount: -${discStr} ETB`);
    amLines.push(`ንዑስ ድምር: ${subStr} ብር`, `ቅናሽ: -${discStr} ብር`);
    escpos.push(...fmtPair32('Subtotal', `${subStr} ETB`), ...fmtPair32('Discount', `-${discStr} ETB`));
  }

  const totStr = formatEtbSantim(totalSantim);
  biLines.push(`ጠቅላላ / Total: ${totStr} ETB`, '────────────────────', 'የክፍያ ዝርዝር / Payments:');
  enLines.push(`Total: ${totStr} ETB`, '--------------------', 'Payments:');
  amLines.push(`ጠቅላላ ድምር: ${totStr} ብር`, '────────────────────', 'የክፍያ ዝርዝር:');
  escpos.push(...fmtPair32('TOTAL', `${totStr} ETB`), '-'.repeat(ESCPOS_MAX_COLS));

  for (const td of tenders) {
    const amtStr = formatEtbSantim(td.amountSantim);
    const refEn = td.reference ? `, Ref ${td.reference}` : '';
    const refAm = td.reference ? `፣ ቁጥር ${td.reference}` : '';
    biLines.push(`• ${td.labelAm} / ${td.labelEn} (${td.statusLabelEn}${refEn}): ${amtStr} ETB`);
    enLines.push(`- ${td.labelEn} (${td.statusLabelEn}${refEn}): ${amtStr} ETB`);
    amLines.push(`• ${td.labelAm} (${td.statusLabelAm}${refAm}): ${amtStr} ብር`);
    escpos.push(...fmtPair32(td.evidenceLevel ? `${td.labelEn} (${td.evidenceLevel})` : td.labelEn, amtStr));
    if (td.reference) {
      escpos.push(...fmtPair32('  Ref:', sanitizeAscii(td.reference)));
    }
  }

  const balStr = formatEtbSantim(params.customerOpenBalanceAfterSantim);
  biLines.push(
    '────────────────────',
    `ቀሪ ጠቅላላ ብድር / Open Credit Balance: ${balStr} ETB`,
    '━━━━━━━━━━━━━━━━━━━━',
    'እናመሰግናለን! / Thank you!',
    'Powered by Daily Close',
    NON_FISCAL_DISCLAIMER_AM,
    NON_FISCAL_DISCLAIMER_EN
  );
  enLines.push(
    '--------------------',
    `Open Credit Balance: ${balStr} ETB`,
    '--------------------',
    'Thank you for your business!',
    'Powered by Daily Close',
    NON_FISCAL_DISCLAIMER_EN
  );
  amLines.push(
    '────────────────────',
    `ቀሪ ጠቅላላ የብድር ዕዳ: ${balStr} ብር`,
    '━━━━━━━━━━━━━━━━━━━━',
    'ስለግብይቱ እናመሰግናለን!',
    'Powered by Daily Close',
    NON_FISCAL_DISCLAIMER_AM
  );
  escpos.push(
    '-'.repeat(ESCPOS_MAX_COLS),
    ...fmtPair32('Open Credit Bal:', `${balStr} ETB`),
    '-'.repeat(ESCPOS_MAX_COLS),
    center32('Thank you!'),
    center32('Powered by Daily Close'),
    ...NON_FISCAL_ESCPOS_LINES.map((line) => center32(line))
  );

  return {
    id: params.invoiceId || params.idempotencyKey,
    idempotencyKey: params.idempotencyKey,
    receiptType: 'pos',
    resourceId: params.invoiceId || null,
    receiptNumber,
    createdAtIso: iso,
    dateTimeEatFormatted: formatted,
    isOfflineGenerated: Boolean(params.isOfflineGenerated ?? !params.invoiceId),
    shopName: params.shopName,
    shopPhone: params.shopPhone || null,
    shopTin: params.shopTin || null,
    customerId: params.customerId || null,
    customerName: params.customerName,
    customerPhone: params.customerPhone || null,
    items,
    subtotalSantim,
    discountSantim,
    totalSantim,
    tenders,
    creditAddedSantim,
    invoiceRemainingSantim: creditAddedSantim,
    customerOpenBalanceSantim: Math.trunc(params.customerOpenBalanceAfterSantim),
    previousBalanceSantim: 0,
    amountPaidSantim: totalSantim - creditAddedSantim,
    remainingBalanceSantim: Math.trunc(params.customerOpenBalanceAfterSantim),
    paymentMethod: tenders.map((t) => t.method).join('+'),
    reference: tenders.find((t) => t.reference)?.reference || null,
    evidenceLevel: null,
    notes: null,
    allocations: [],
    textBilingual: biLines.join('\n'),
    textAm: amLines.join('\n'),
    textEn: enLines.join('\n'),
    escposLines: escpos,
  };
}

export function buildRepaymentReceiptOffline(params: {
  idempotencyKey: string;
  repaymentId?: string | null;
  receiptNumber?: string | null;
  shopName: string;
  shopPhone?: string | null;
  shopTin?: string | null;
  customerId: string;
  customerName: string;
  customerPhone?: string | null;
  previousBalanceSantim: number;
  amountPaidSantim: number;
  remainingBalanceSantim: number;
  paymentMethod: string;
  reference?: string | null;
  notes?: string | null;
  allocations?: ReceiptAllocationLine[];
  createdAt?: string | Date;
  isOfflineGenerated?: boolean;
}): BilingualReceipt {
  const { iso, formatted } = formatEatDateTime(params.createdAt);
  const receiptTimestamp = formatReceiptTimestamp(iso);
  const idPart = (params.repaymentId || params.idempotencyKey).slice(0, 8).toUpperCase();
  const receiptNumber = params.receiptNumber || `RCP-PAY-${idPart}`;
  const methodLower = params.paymentMethod.trim().toLowerCase();
  const evidenceLevel =
    params.reference && ['telebirr', 'cbe', 'bank'].includes(methodLower) ? 'L2' : 'L3';
  const meta = resolveTenderLabels(methodLower, evidenceLevel);

  const prevStr = formatEtbSantim(params.previousBalanceSantim);
  const paidStr = formatEtbSantim(params.amountPaidSantim);
  const remStr = formatEtbSantim(params.remainingBalanceSantim);
  const ref = params.reference?.trim() || null;
  const note = params.notes?.trim() || null;

  const metaEn = [...(params.shopTin ? [`TIN: ${params.shopTin}`] : []), ...(params.shopPhone ? [`Tel: ${params.shopPhone}`] : [])];
  const metaAm = [...(params.shopTin ? [`TIN: ${params.shopTin}`] : []), ...(params.shopPhone ? [`ስልክ: ${params.shopPhone}`] : [])];
  const metaBi = [...(params.shopTin ? [`TIN: ${params.shopTin}`] : []), ...(params.shopPhone ? [`ስልክ / Tel: ${params.shopPhone}`] : [])];

  const textBilingual = [
    `🧾 ${params.shopName}`,
    ...metaBi,
    '━━━━━━━━━━━━━━━━━━━━',
    `የብድር ክፍያ ደረሰኝ / Credit Repayment Receipt: ${receiptNumber}`,
    `ቀን / Date: ${receiptTimestamp}`,
    `ደንበኛ / Customer: ${params.customerName}`,
    '────────────────────',
    `ቀዳሚ ዕዳ / Previous Balance: ${prevStr} ETB`,
    `የተከፈለ / Amount Paid: ${paidStr} ETB`,
    `ዘዴ / Method: ${meta.labelAm} / ${meta.labelEn} (${meta.statusLabelEn})`,
    ...(ref ? [`ማመሳከሪያ / Ref: ${ref}`] : []),
    ...(note ? [`ማስታወሻ / Note: ${note}`] : []),
    '────────────────────',
    `ቀሪ ዕዳ / Remaining Balance: ${remStr} ETB`,
    '━━━━━━━━━━━━━━━━━━━━',
    'እናመሰግናለን! / Thank you!',
    'Powered by Daily Close',
    NON_FISCAL_DISCLAIMER_AM,
    NON_FISCAL_DISCLAIMER_EN,
  ].join('\n');

  const textEn = [
    params.shopName,
    ...metaEn,
    '--------------------',
    `Credit Repayment Receipt: ${receiptNumber}`,
    `Date: ${receiptTimestamp}`,
    `Customer: ${params.customerName}`,
    '--------------------',
    `Previous Balance: ${prevStr} ETB`,
    `Amount Paid: ${paidStr} ETB`,
    `Method: ${meta.labelEn} (${meta.statusLabelEn})`,
    ...(ref ? [`Ref: ${ref}`] : []),
    ...(note ? [`Note: ${note}`] : []),
    '--------------------',
    `Remaining Balance: ${remStr} ETB`,
    '--------------------',
    'Thank you for your payment!',
    'Powered by Daily Close',
    NON_FISCAL_DISCLAIMER_EN,
  ].join('\n');

  const textAm = [
    `🧾 ${params.shopName}`,
    ...metaAm,
    '━━━━━━━━━━━━━━━━━━━━',
    `የብድር ክፍያ ደረሰኝ: ${receiptNumber}`,
    `ቀን እና ሰዓት: ${receiptTimestamp}`,
    `ደንበኛ: ${params.customerName}`,
    '────────────────────',
    `ቀዳሚ ዕዳ: ${prevStr} ብር`,
    `የተከፈለ መጠን: ${paidStr} ብር`,
    `የክፍያ ዘዴ: ${meta.labelAm} (${meta.statusLabelAm})`,
    ...(ref ? [`ማመሳከሪያ: ${ref}`] : []),
    ...(note ? [`ማስታወሻ: ${note}`] : []),
    '────────────────────',
    `ቀሪ ዕዳ: ${remStr} ብር`,
    '━━━━━━━━━━━━━━━━━━━━',
    'ስለክፍያው እናመሰግናለን!',
    'Powered by Daily Close',
    NON_FISCAL_DISCLAIMER_AM,
  ].join('\n');

  const escpos: string[] = [
    center32(params.shopName),
    ...(params.shopTin ? [center32(`TIN: ${params.shopTin}`)] : []),
    ...(params.shopPhone ? [center32(`Tel: ${params.shopPhone}`)] : []),
    '-'.repeat(ESCPOS_MAX_COLS),
    center32('CREDIT REPAYMENT RECEIPT'),
    ...fmtPair32('Receipt:', receiptNumber),
    ...fmtPair32('Date:', receiptTimestamp),
    ...fmtPair32('Cust:', sanitizeAscii(params.customerName, 'Customer')),
    '-'.repeat(ESCPOS_MAX_COLS),
    ...fmtPair32('Prev Balance:', `${prevStr} ETB`),
    ...fmtPair32('Amount Paid:', `${paidStr} ETB`),
    ...fmtPair32('Method:', `${meta.labelEn} (${evidenceLevel})`),
    ...(ref ? fmtPair32('Ref:', sanitizeAscii(ref)) : []),
    '-'.repeat(ESCPOS_MAX_COLS),
    ...fmtPair32('Rem Balance:', `${remStr} ETB`),
    '-'.repeat(ESCPOS_MAX_COLS),
    center32('Thank you!'),
    center32('Powered by Daily Close'),
    ...NON_FISCAL_ESCPOS_LINES.map((line) => center32(line)),
  ];

  return {
    id: params.repaymentId || params.idempotencyKey,
    idempotencyKey: params.idempotencyKey,
    receiptType: 'repayment',
    resourceId: params.repaymentId || null,
    receiptNumber,
    createdAtIso: iso,
    dateTimeEatFormatted: formatted,
    isOfflineGenerated: Boolean(params.isOfflineGenerated ?? !params.repaymentId),
    shopName: params.shopName,
    shopPhone: params.shopPhone || null,
    shopTin: params.shopTin || null,
    customerId: params.customerId,
    customerName: params.customerName,
    customerPhone: params.customerPhone || null,
    items: [],
    subtotalSantim: 0,
    discountSantim: 0,
    totalSantim: Math.trunc(params.amountPaidSantim),
    tenders: [],
    creditAddedSantim: 0,
    invoiceRemainingSantim: Math.trunc(params.remainingBalanceSantim),
    customerOpenBalanceSantim: Math.trunc(params.remainingBalanceSantim),
    previousBalanceSantim: Math.trunc(params.previousBalanceSantim),
    amountPaidSantim: Math.trunc(params.amountPaidSantim),
    remainingBalanceSantim: Math.trunc(params.remainingBalanceSantim),
    paymentMethod: meta.method,
    reference: ref,
    evidenceLevel,
    notes: note,
    allocations: params.allocations || [],
    textBilingual,
    textAm,
    textEn,
    escposLines: escpos,
  };
}

export function posReceiptFromApi(dto: POSReceiptResponse, idempotencyKey?: string): BilingualReceipt {
  return {
    id: dto.invoiceId,
    idempotencyKey: idempotencyKey || dto.invoiceId,
    receiptType: 'pos',
    resourceId: dto.invoiceId,
    receiptNumber: dto.receiptNumber,
    createdAtIso: dto.dateTimeIso,
    dateTimeEatFormatted: dto.dateTimeEatFormatted,
    isOfflineGenerated: false,
    shopName: dto.shopName,
    shopPhone: dto.shopPhone || null,
    shopTin: dto.shopTin || null,
    customerId: dto.customerId,
    customerName: dto.customerName,
    customerPhone: dto.customerPhone || null,
    items: dto.items.map((it) => ({
      productId: it.productId,
      sku: it.sku,
      name: it.name,
      quantity: it.quantity,
      uom: it.uom,
      unitPriceSantim: it.unitPriceSantim,
      subtotalSantim: it.subtotalSantim,
    })),
    subtotalSantim: dto.subtotalSantim,
    discountSantim: dto.discountSantim,
    totalSantim: dto.totalSantim,
    tenders: dto.tenders.map((t) => ({
      method: t.method,
      labelEn: t.labelEn,
      labelAm: t.labelAm,
      amountSantim: t.amountSantim,
      reference: t.reference || null,
      evidenceLevel: t.evidenceLevel || null,
      statusLabelEn: t.statusLabelEn,
      statusLabelAm: t.statusLabelAm,
    })),
    creditAddedSantim: dto.creditAddedSantim,
    invoiceRemainingSantim: dto.invoiceRemainingSantim,
    customerOpenBalanceSantim: dto.customerOpenBalanceSantim,
    previousBalanceSantim: 0,
    amountPaidSantim: dto.totalSantim - dto.creditAddedSantim,
    remainingBalanceSantim: dto.customerOpenBalanceSantim,
    paymentMethod: dto.tenders.map((t) => t.method).join('+'),
    reference: dto.tenders.find((t) => t.reference)?.reference || null,
    evidenceLevel: null,
    notes: null,
    allocations: [],
    textBilingual: dto.textBilingual,
    textAm: dto.textAm,
    textEn: dto.textEn,
    escposLines: dto.escposLines,
  };
}

export function repaymentReceiptFromApi(dto: RepaymentReceiptResponse, idempotencyKey?: string): BilingualReceipt {
  return {
    id: dto.repaymentId,
    idempotencyKey: idempotencyKey || dto.repaymentId,
    receiptType: 'repayment',
    resourceId: dto.repaymentId,
    receiptNumber: dto.receiptNumber,
    createdAtIso: dto.dateTimeIso,
    dateTimeEatFormatted: dto.dateTimeEatFormatted,
    isOfflineGenerated: false,
    shopName: dto.shopName,
    shopPhone: dto.shopPhone || null,
    shopTin: dto.shopTin || null,
    customerId: dto.customerId,
    customerName: dto.customerName,
    customerPhone: dto.customerPhone || null,
    items: [],
    subtotalSantim: 0,
    discountSantim: 0,
    totalSantim: dto.amountPaidSantim,
    tenders: [],
    creditAddedSantim: 0,
    invoiceRemainingSantim: dto.remainingBalanceSantim,
    customerOpenBalanceSantim: dto.remainingBalanceSantim,
    previousBalanceSantim: dto.previousBalanceSantim,
    amountPaidSantim: dto.amountPaidSantim,
    remainingBalanceSantim: dto.remainingBalanceSantim,
    paymentMethod: dto.paymentMethod,
    reference: dto.reference || null,
    evidenceLevel: dto.evidenceLevel,
    notes: dto.notes || null,
    allocations: dto.allocations.map((a) => ({
      invoiceId: a.invoiceId,
      invoiceNumber: a.invoiceNumber,
      allocatedSantim: a.allocatedSantim,
      remainingSantim: a.remainingSantim,
      state: a.state,
    })),
    textBilingual: dto.textBilingual,
    textAm: dto.textAm,
    textEn: dto.textEn,
    escposLines: dto.escposLines,
  };
}
