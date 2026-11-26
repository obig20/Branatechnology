/**
 * daily-close-pwa/src/printer.ts
 *
 * WhatsApp One-Tap Deep-Link & Web Bluetooth 58mm ESC/POS Thermal Printer Driver.
 * Includes Ethiopian phone normalization (09.../07... -> 251...), Web Share API
 * fallback, ESC/POS BLE chunked printing, and mobile print/clipboard fallbacks.
 */

import { type BilingualReceipt, getReceiptText, type ReceiptLanguage } from './receipts.ts';

// Minimal Web Bluetooth interfaces for strict TypeScript builds without external deps
interface BluetoothRemoteGATTCharacteristicLike {
  properties?: { write?: boolean; writeWithoutResponse?: boolean };
  writeValueWithResponse?: (value: BufferSource) => Promise<void>;
  writeValueWithoutResponse?: (value: BufferSource) => Promise<void>;
  writeValue?: (value: BufferSource) => Promise<void>;
}

interface BluetoothRemoteGATTServiceLike {
  getCharacteristics(): Promise<BluetoothRemoteGATTCharacteristicLike[]>;
}

interface BluetoothRemoteGATTServerLike {
  connected: boolean;
  connect(): Promise<BluetoothRemoteGATTServerLike>;
  disconnect(): void;
  getPrimaryServices(): Promise<BluetoothRemoteGATTServiceLike[]>;
}

interface BluetoothDeviceLike {
  name?: string;
  gatt?: BluetoothRemoteGATTServerLike;
}

interface BluetoothNavigatorLike {
  requestDevice(options: {
    acceptAllDevices?: boolean;
    optionalServices?: string[];
  }): Promise<BluetoothDeviceLike>;
}

const THERMAL_PRINTER_SERVICES = [
  '000018f0-0000-1000-8000-00805f9b34fb',
  '0000ff00-0000-1000-8000-00805f9b34fb',
  '0000ffe0-0000-1000-8000-00805f9b34fb',
  '49535343-fe7d-4ae5-8fa9-9fafd205e455',
  'e7810a71-73ae-499d-8c15-faa9aef0c3f2',
  '0000ae30-0000-1000-8000-00805f9b34fb',
];

/**
 * Normalize Ethiopian phone numbers to wa.me international format without leading `+`.
 * Examples:
 *   "0911234567"     -> "251911234567"
 *   "0711234567"     -> "251711234567"
 *   "+251 911 234567" -> "251911234567"
 *   "911234567"      -> "251911234567"
 */
export function normalizeEthiopianPhone(phone?: string | null): string | null {
  if (!phone) return null;
  let digits = phone.replace(/[^\d]/g, '');
  if (!digits) return null;

  if (digits.startsWith('00251')) {
    digits = digits.slice(2);
  }
  if (digits.startsWith('0') && digits.length === 10 && (digits[1] === '9' || digits[1] === '7')) {
    return `251${digits.slice(1)}`;
  }
  if (digits.length === 9 && (digits[0] === '9' || digits[0] === '7')) {
    return `251${digits}`;
  }
  if (digits.startsWith('251') && digits.length === 12 && (digits[3] === '9' || digits[3] === '7')) {
    return digits;
  }
  if (digits.length >= 10 && digits.length <= 15 && !digits.startsWith('0')) {
    return digits;
  }
  return null;
}

export function buildWhatsAppShareUrl(receiptText: string, customerPhone?: string | null): string {
  const normalized = normalizeEthiopianPhone(customerPhone);
  const encoded = encodeURIComponent(receiptText);
  return normalized ? `https://wa.me/${normalized}?text=${encoded}` : `https://wa.me/?text=${encoded}`;
}

export async function shareReceiptWhatsApp(
  receipt: BilingualReceipt,
  lang: ReceiptLanguage
): Promise<{ channel: 'whatsapp'; url: string; usedWebShare: boolean }> {
  const text = getReceiptText(receipt, lang);
  const url = buildWhatsAppShareUrl(text, receipt.customerPhone);
  const normalizedPhone = normalizeEthiopianPhone(receipt.customerPhone);

  if (!normalizedPhone && typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
    try {
      const opened = window.open(url, '_blank', 'noopener,noreferrer');
      if (opened) return { channel: 'whatsapp', url, usedWebShare: false };
      await navigator.share({ title: `${receipt.shopName} - ${receipt.receiptNumber}`, text });
      return { channel: 'whatsapp', url, usedWebShare: true };
    } catch {
      return { channel: 'whatsapp', url, usedWebShare: false };
    }
  }

  const win = window.open(url, '_blank', 'noopener,noreferrer');
  if (!win) {
    window.location.href = url;
  }
  return { channel: 'whatsapp', url, usedWebShare: false };
}

export async function copyReceiptText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fallback below
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

/** Build 58mm ESC/POS byte stream (32 columns/line, ASCII safe + feed + cut). */
export function buildEscPosBuffer(lines: string[]): Uint8Array {
  const encoder = new TextEncoder();
  const chunks: number[] = [
    0x1b, 0x40, // ESC @ initialize printer
  ];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] || '';
    const isHeader = i === 0;
    const isEmphasis = isHeader || line.startsWith('TOTAL') || line.startsWith('Rem Balance:');

    if (isEmphasis) {
      chunks.push(0x1b, 0x45, 0x01); // Bold on
    }
    const bytes = encoder.encode(`${line}\n`);
    for (let b = 0; b < bytes.length; b++) {
      chunks.push(bytes[b]);
    }
    if (isEmphasis) {
      chunks.push(0x1b, 0x45, 0x00); // Bold off
    }
  }

  // Feed 4 blank lines and partial paper cut (GS V 66 0)
  chunks.push(0x0a, 0x0a, 0x0a, 0x0a, 0x1d, 0x56, 0x42, 0x00);
  return new Uint8Array(chunks);
}

export function isWebBluetoothAvailable(): boolean {
  const nav = navigator as unknown as { bluetooth?: BluetoothNavigatorLike };
  return typeof nav !== 'undefined' && Boolean(nav.bluetooth && typeof nav.bluetooth.requestDevice === 'function');
}

function escapePrintHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' })[ch]!);
}

export function triggerBrowser58mmPrint(receiptText: string): void {
  let host = document.querySelector<HTMLElement>('#thermal-print-sheet');
  if (!host) {
    host = document.createElement('div');
    host.id = 'thermal-print-sheet';
    document.body.appendChild(host);
  }
  host.innerHTML = `<pre class="thermal-print-pre">${escapePrintHtml(receiptText)}</pre>`;
  window.print();
}

export async function printReceiptThermal58mm(
  receipt: BilingualReceipt,
  lang: ReceiptLanguage
): Promise<{ mode: 'bluetooth' | 'browser_print'; messageEn: string; messageAm: string; deviceName?: string }> {
  const escposBytes = buildEscPosBuffer(receipt.escposLines);

  if (isWebBluetoothAvailable()) {
    try {
      const bt = (navigator as unknown as { bluetooth: BluetoothNavigatorLike }).bluetooth;
      const device = await bt.requestDevice({
        acceptAllDevices: true,
        optionalServices: THERMAL_PRINTER_SERVICES,
      });
      const server = await device.gatt?.connect();
      if (server) {
        try {
          const services = await server.getPrimaryServices();
          let writeChar: BluetoothRemoteGATTCharacteristicLike | null = null;
          for (const svc of services) {
            const chars = await svc.getCharacteristics();
            for (const c of chars) {
              if (c.properties?.writeWithoutResponse || c.properties?.write) {
                writeChar = c;
                break;
              }
            }
            if (writeChar) break;
          }

          if (writeChar) {
            const CHUNK_SIZE = 20;
            for (let offset = 0; offset < escposBytes.length; offset += CHUNK_SIZE) {
              const slice = escposBytes.slice(offset, offset + CHUNK_SIZE);
              if (writeChar.properties?.writeWithoutResponse && writeChar.writeValueWithoutResponse) {
                await writeChar.writeValueWithoutResponse(slice);
              } else if (writeChar.writeValueWithResponse) {
                await writeChar.writeValueWithResponse(slice);
              } else if (writeChar.writeValue) {
                await writeChar.writeValue(slice);
              }
              await new Promise((r) => window.setTimeout(r, 15));
            }
            return {
              mode: 'bluetooth',
              deviceName: device.name || '58mm Thermal Printer',
              messageEn: `Sent to Bluetooth printer (${device.name || '58mm POS'}).`,
              messageAm: `ወደ ብሉቱዝ ማተሚያ (${device.name || '58mm'}) ተልኳል።`,
            };
          }
        } finally {
          if (server.connected) server.disconnect();
        }
      }
    } catch {
      // User cancelled BLE picker or printer doesn't expose GATT serial -> clean print/copy fallback
    }
  }

  const text = getReceiptText(receipt, lang);
  await copyReceiptText(text);
  triggerBrowser58mmPrint(text);
  return {
    mode: 'browser_print',
    messageEn: 'Opened mobile print sheet & copied receipt text.',
    messageAm: 'የስልክ ማተሚያ ተከፍቷል፣ ደረሰኙም ተቀድቷል።',
  };
}
