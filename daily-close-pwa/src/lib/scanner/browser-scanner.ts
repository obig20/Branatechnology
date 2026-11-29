'use client'

import { BrowserMultiFormatReader, type IScannerControls } from '@zxing/browser'

export async function startBarcodeScanner(
  video: HTMLVideoElement,
  onResult: (text: string) => void,
): Promise<IScannerControls> {
  const reader = new BrowserMultiFormatReader()
  return reader.decodeFromVideoDevice(undefined, video, (result) => {
    if (result) onResult(result.getText())
  })
}
