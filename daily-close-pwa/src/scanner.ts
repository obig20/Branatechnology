/**
 * daily-close-pwa/src/scanner.ts
 *
 * Universal Camera Barcode & QR Scanner:
 *   - Path A (Fast Native): Hardware-accelerated BarcodeDetector API (Chrome / Edge Android)
 *   - Path B (Universal Fallback): @zxing/browser BrowserMultiFormatReader (iOS Safari, Firefox, older WebViews)
 *   - Supports Product Barcodes (EAN-13, EAN-8, UPC-A, UPC-E, Code-128, Code-39) & Receipt QR Codes
 *   - Torch / flashlight toggle when supported by rear camera
 *   - Clean MediaStream & ZXing teardown on detection, close, navigation, or tab switch
 */

import { BrowserMultiFormatReader, type IScannerControls } from '@zxing/browser';
import { BarcodeFormat, DecodeHintType } from '@zxing/library';

declare global {
  class BarcodeDetector {
    constructor(options?: { formats: string[] });
    static getSupportedFormats(): Promise<string[]>;
    detect(image: ImageBitmapSource): Promise<Array<{ rawValue: string; format: string }>>;
  }
}

export type ScanCallback = (barcode: string) => void;

export type ScannerOptions = {
  mode?: 'product' | 'receipt_qr';
  title?: string;
  subtitle?: string;
  manualPlaceholder?: string;
};

const TARGET_NATIVE_FORMATS = [
  'ean_13',
  'ean_8',
  'upc_a',
  'upc_e',
  'code_128',
  'code_39',
  'qr_code',
];

let activeStream: MediaStream | null = null;
let activeZxingControls: IScannerControls | null = null;
let scanInterval: number | null = null;
let cleanupListeners: (() => void) | null = null;

export function isCameraScannerSupported(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)
  );
}

async function createNativeDetector(): Promise<BarcodeDetector | null> {
  if (!('BarcodeDetector' in window)) return null;
  try {
    if (typeof BarcodeDetector.getSupportedFormats === 'function') {
      const supported = await BarcodeDetector.getSupportedFormats();
      const usable = TARGET_NATIVE_FORMATS.filter((f) => supported.includes(f));
      if (!usable.includes('qr_code') && usable.length === 0) {
        return null;
      }
      return new BarcodeDetector({ formats: usable });
    }
    return new BarcodeDetector({ formats: TARGET_NATIVE_FORMATS });
  } catch {
    return null;
  }
}

export function openCameraBarcodeScanner(onScan: ScanCallback, options?: ScannerOptions): void {
  closeCameraBarcodeScanner();

  const isReceipt = options?.mode === 'receipt_qr';
  const titleText =
    options?.title ||
    (isReceipt ? 'Scan Telebirr / CBE Receipt QR' : 'Scan Barcode / በካሜራ ይቃኙ');
  const subText =
    options?.subtitle ||
    (isReceipt
      ? "Point camera at the QR code on the customer's transfer receipt."
      : 'Point camera at barcode on product package.');
  const manualPlaceholder =
    options?.manualPlaceholder ||
    (isReceipt ? 'Or enter FT... / TB... transaction ID...' : 'Or enter barcode manually...');
  const inputMode = isReceipt ? 'text' : 'numeric';

  const modalHtml = `
    <div class="scanner-backdrop" id="scanner-modal-backdrop">
      <div class="scanner-card" role="dialog" aria-modal="true" aria-labelledby="scanner-modal-title">
        <div class="scanner-header">
          <div class="scanner-title-group">
            <h3 id="scanner-modal-title">${titleText}</h3>
            <p>${subText}</p>
          </div>
          <div style="display:flex;gap:8px;align-items:center;">
            <button class="scanner-torch-btn" id="btn-toggle-torch" type="button" style="display:none;" aria-pressed="false">🔦 Torch / መብራት</button>
            <button class="scanner-close-btn" id="btn-close-scanner" type="button" aria-label="Close">✕</button>
          </div>
        </div>

        <div class="scanner-viewport-wrapper">
          <video id="scanner-video-preview" autoplay playsinline muted></video>
          <div class="scanner-reticle">
            <div class="scanner-scanline"></div>
          </div>
          <div id="scanner-status" class="scanner-status-overlay">Starting camera...</div>
        </div>

        <div class="scanner-footer">
          <form id="scanner-manual-form" class="scanner-manual-entry">
            <input
              id="scanner-manual-input"
              type="text"
              inputmode="${inputMode}"
              placeholder="${manualPlaceholder}"
              autocomplete="off"
            />
            <button class="btn btn-secondary" type="submit">Submit</button>
          </form>
        </div>
      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', modalHtml);

  const backdrop = document.querySelector<HTMLDivElement>('#scanner-modal-backdrop');
  const closeBtn = document.querySelector<HTMLButtonElement>('#btn-close-scanner');
  const torchBtn = document.querySelector<HTMLButtonElement>('#btn-toggle-torch');
  const video = document.querySelector<HTMLVideoElement>('#scanner-video-preview');
  const statusOverlay = document.querySelector<HTMLDivElement>('#scanner-status');
  const manualForm = document.querySelector<HTMLFormElement>('#scanner-manual-form');
  const manualInput = document.querySelector<HTMLInputElement>('#scanner-manual-input');

  let completed = false;
  let torchEnabled = false;

  const teardown = () => {
    closeCameraBarcodeScanner();
  };

  const handleDetected = (rawCode: string) => {
    const clean = rawCode.trim();
    if (!clean || completed) return;
    completed = true;
    if ('vibrate' in navigator) navigator.vibrate(40);
    teardown();
    onScan(clean);
  };

  const onVisibilityOrNav = () => {
    if (document.hidden) teardown();
  };
  const onHashChange = () => teardown();
  document.addEventListener('visibilitychange', onVisibilityOrNav);
  window.addEventListener('hashchange', onHashChange);
  cleanupListeners = () => {
    document.removeEventListener('visibilitychange', onVisibilityOrNav);
    window.removeEventListener('hashchange', onHashChange);
  };

  closeBtn?.addEventListener('click', teardown);
  backdrop?.addEventListener('click', (e) => {
    if (e.target === backdrop) teardown();
  });

  manualForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    const val = (manualInput?.value || '').trim();
    if (val) handleDetected(val);
  });

  if (!isCameraScannerSupported() || !video) {
    if (statusOverlay) {
      statusOverlay.textContent =
        'Camera not supported — type code below / ካሜራ የለም — ከታች ይጻፉ';
    }
    manualInput?.focus();
    return;
  }

  const bindTorchIfSupported = (stream: MediaStream | null) => {
    if (!stream || !torchBtn) return;
    const track = stream.getVideoTracks()[0];
    if (!track || typeof track.getCapabilities !== 'function') return;
    try {
      const caps = track.getCapabilities() as { torch?: boolean };
      if (!caps.torch) return;
      torchBtn.style.display = 'inline-flex';
      torchBtn.onclick = async () => {
        try {
          torchEnabled = !torchEnabled;
          await track.applyConstraints({
            advanced: [{ torch: torchEnabled } as MediaTrackConstraintSet],
          });
          torchBtn.classList.toggle('active', torchEnabled);
          torchBtn.setAttribute('aria-pressed', String(torchEnabled));
        } catch {
          torchEnabled = false;
        }
      };
    } catch {
      // torch capability unsupported
    }
  };

  const showCameraBlockedError = () => {
    if (statusOverlay) {
      statusOverlay.style.display = 'block';
      statusOverlay.textContent =
        'Camera blocked — allow camera permission in browser settings or type code below / ካሜራ ተከልክሏል — በብራውዘር ቅንብር ይፍቀዱ ወይም ከታች ይጻፉ';
      statusOverlay.style.background = 'rgba(155, 61, 50, 0.9)';
    }
    manualInput?.focus();
  };

  const constraints: MediaStreamConstraints = {
    video: {
      facingMode: { ideal: 'environment' },
      width: { ideal: 1280 },
      height: { ideal: 720 },
    },
    audio: false,
  };

  void (async () => {
    const nativeDetector = await createNativeDetector();
    if (!document.querySelector('#scanner-modal-backdrop')) return;

    // Path A: Hardware-accelerated native BarcodeDetector
    if (nativeDetector) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia(constraints);
        if (!document.querySelector('#scanner-modal-backdrop')) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        activeStream = stream;
        video.srcObject = stream;
        video.setAttribute('playsinline', 'true');
        await video.play().catch(() => {});
        if (statusOverlay) statusOverlay.style.display = 'none';
        bindTorchIfSupported(stream);

        scanInterval = window.setInterval(async () => {
          if (!activeStream || completed || video.readyState < video.HAVE_CURRENT_DATA) return;
          try {
            const barcodes = await nativeDetector.detect(video);
            if (barcodes.length > 0 && barcodes[0].rawValue) {
              handleDetected(barcodes[0].rawValue);
            }
          } catch {
            // ignore transient frame errors
          }
        }, 100);
        return;
      } catch {
        showCameraBlockedError();
        return;
      }
    }

    // Path B: Universal @zxing/browser fallback (iOS Safari, Firefox, older Android WebViews)
    try {
      const hints = new Map();
      hints.set(DecodeHintType.POSSIBLE_FORMATS, [
        BarcodeFormat.EAN_13,
        BarcodeFormat.EAN_8,
        BarcodeFormat.UPC_A,
        BarcodeFormat.UPC_E,
        BarcodeFormat.CODE_128,
        BarcodeFormat.CODE_39,
        BarcodeFormat.QR_CODE,
      ]);
      const reader = new BrowserMultiFormatReader(hints);
      activeZxingControls = await reader.decodeFromConstraints(
        constraints,
        video,
        (result) => {
          if (result && !completed) {
            handleDetected(result.getText());
          }
        },
      );
      if (!document.querySelector('#scanner-modal-backdrop')) {
        closeCameraBarcodeScanner();
        return;
      }
      if (statusOverlay) statusOverlay.style.display = 'none';
      const zxingStream = video.srcObject as MediaStream | null;
      if (zxingStream) {
        activeStream = zxingStream;
        bindTorchIfSupported(zxingStream);
      }
    } catch {
      showCameraBlockedError();
    }
  })();
}

export function closeCameraBarcodeScanner(): void {
  if (scanInterval) {
    clearInterval(scanInterval);
    scanInterval = null;
  }
  if (activeZxingControls) {
    try {
      activeZxingControls.stop();
    } catch {
      // ignore stop errors
    }
    activeZxingControls = null;
  }
  if (activeStream) {
    activeStream.getTracks().forEach((t) => {
      try {
        t.stop();
      } catch {
        // ignore
      }
    });
    activeStream = null;
  }
  const video = document.querySelector<HTMLVideoElement>('#scanner-video-preview');
  if (video && video.srcObject) {
    const s = video.srcObject as MediaStream;
    if (typeof s.getTracks === 'function') {
      s.getTracks().forEach((t) => t.stop());
    }
    video.srcObject = null;
  }
  if (cleanupListeners) {
    cleanupListeners();
    cleanupListeners = null;
  }
  const modal = document.querySelector('#scanner-modal-backdrop');
  if (modal) modal.remove();
}
