export type DigitalProvider = 'telebirr' | 'cbe' | 'boa' | 'unknown'

export interface ParsedDigitalReceipt {
  provider: DigitalProvider
  reference: string
  amountEtb: number | null
  receiptUrl: string | null
  rawText: string
  hasFullSmsSlip: boolean
}

export interface UsedReferenceLike {
  reference: string
  provider?: string
  status?: string
  operationId?: string
  createdAt?: string
}

export function normalizeReferenceCode(raw: string): string {
  return raw.trim().replace(/\s+/g, '').toUpperCase()
}

export function parseDigitalReceipt(
  rawInput: string,
  fallbackMethod?: 'telebirr' | 'cbe_birr' | 'cbe' | 'boa',
): ParsedDigitalReceipt | null {
  const cleanText = rawInput.trim()
  if (!cleanText) return null

  const fallbackProvider: DigitalProvider =
    fallbackMethod === 'telebirr'
      ? 'telebirr'
      : fallbackMethod === 'boa'
        ? 'boa'
        : fallbackMethod === 'cbe_birr' || fallbackMethod === 'cbe'
          ? 'cbe'
          : 'unknown'

  let provider: DigitalProvider = 'unknown'
  let receiptUrl: string | null = null
  let reference = ''
  const lower = cleanText.toLowerCase()

  const urlMatch = cleanText.match(/(https?:\/\/[^\s<>'"]+)/i)
  if (urlMatch) {
    const candidateUrl = urlMatch[1].replace(/[.,;)]+$/, '')
    try {
      const parsedUrl = new URL(candidateUrl)
      const host = parsedUrl.hostname.toLowerCase()
      if (host.endsWith('ethiotelecom.et') || lower.includes('telebirr')) {
        provider = 'telebirr'
        receiptUrl = candidateUrl
      } else if (host.endsWith('cbe.com.et') || lower.includes('cbe')) {
        provider = 'cbe'
        receiptUrl = candidateUrl
      } else if (
        host.endsWith('bankofabyssinia.com') ||
        host.endsWith('boa.et') ||
        lower.includes('abyssinia')
      ) {
        provider = 'boa'
        receiptUrl = candidateUrl
      }
    } catch {
      // Ignore malformed URL and fall back to text/reference parsing
    }
  }

  if (provider === 'unknown') {
    if (lower.includes('telebirr') || cleanText.includes('ቴሌብር')) {
      provider = 'telebirr'
    } else if (
      lower.includes('bank of abyssinia') ||
      lower.includes('abyssinia') ||
      cleanText.includes('አቢሲኒያ') ||
      /\bboa\b/i.test(cleanText)
    ) {
      provider = 'boa'
    } else if (
      lower.includes('cbe') ||
      lower.includes('commercial bank') ||
      cleanText.includes('ንግድ ባንክ')
    ) {
      provider = 'cbe'
    }
  }

  // Extract ETB amount via integer santim rounding
  let amountEtb: number | null = null
  const amtMatch =
    cleanText.match(/(?:ETB|Birr|ብር)\s*([\d,]+(?:\.\d{1,2})?)/i) ??
    cleanText.match(/([\d,]+(?:\.\d{1,2})?)\s*(?:ETB|Birr|ብር)/i)
  if (amtMatch) {
    const numeric = Number(amtMatch[1].replace(/,/g, ''))
    if (Number.isFinite(numeric) && numeric > 0) {
      amountEtb = Math.round(numeric * 100) / 100
    }
  }

  // Extract reference ID from structured SMS or QR URL
  const refMatch = cleanText.match(
    /(?:Transaction\s+(?:number|ID|no)|Txn\s*ID|Txn\s*no|Txn\s*#|Ref\s*No|Reference\s*No|Ref|ትራንዛክሽን|የሂሳብ\s+ቁጥር(?:\/ትራንዛክሽን)?)\s*[:.]?\s*([A-Za-z0-9_-]{4,36})/i,
  )
  if (refMatch) {
    reference = refMatch[1].trim().toUpperCase()
  } else if (receiptUrl) {
    try {
      const parsedUrl = new URL(receiptUrl)
      for (const key of ['id', 'trx', 'ref', 'reference', 'txnid', 'transactionid']) {
        const val =
          parsedUrl.searchParams.get(key) ??
          parsedUrl.searchParams.get(key.toUpperCase())
        if (val && val.trim()) {
          reference = val.trim().toUpperCase()
          break
        }
      }
      if (!reference) {
        const pathMatch = parsedUrl.pathname.match(
          /\/(?:receipt|slip|trx)\/([A-Za-z0-9_-]{6,36})/i,
        )
        if (pathMatch) reference = pathMatch[1].trim().toUpperCase()
      }
      if (!reference) {
        const tokenMatch = receiptUrl.match(/\b((?:FT|TB|BOA|ABY)[A-Za-z0-9]{5,32})\b/i)
        if (tokenMatch) reference = tokenMatch[1].trim().toUpperCase()
      }
    } catch {
      // Ignore URL errors
    }
  } else {
    const bareMatch = cleanText.match(/^[A-Za-z0-9_-]{3,36}$/)
    if (bareMatch) {
      reference = bareMatch[0].toUpperCase()
    } else {
      const embeddedToken = cleanText.match(/\b((?:FT|TB|BOA|ABY|BTL|BKL)[A-Za-z0-9_-]{5,32})\b/i)
      if (embeddedToken) reference = embeddedToken[1].toUpperCase()
    }
  }

  if (!reference) {
    const compact = normalizeReferenceCode(cleanText)
    if (compact.length >= 3 && compact.length <= 36 && /^[A-Za-z0-9_-]+$/.test(compact)) {
      reference = compact
    } else {
      return null
    }
  }

  if (provider === 'unknown') {
    if (reference.startsWith('BOA') || reference.startsWith('ABY')) {
      provider = 'boa'
    } else if (reference.startsWith('FT')) {
      provider = 'cbe'
    } else if (
      reference.startsWith('TB') ||
      reference.startsWith('BTL') ||
      reference.startsWith('BKL') ||
      reference.startsWith('10')
    ) {
      provider = 'telebirr'
    } else {
      provider = fallbackProvider
    }
  }

  const hasFullSmsSlip =
    amountEtb != null &&
    amountEtb > 0 &&
    !receiptUrl &&
    cleanText.length > reference.length + 8

  return {
    provider,
    reference,
    amountEtb,
    receiptUrl,
    rawText: cleanText,
    hasFullSmsSlip,
  }
}

export function findDuplicateDigitalReference<T extends UsedReferenceLike>(
  rawInputOrRef: string,
  records: T[],
  fallbackMethod?: 'telebirr' | 'cbe_birr' | 'cbe' | 'boa',
): { reference: string; existing: T } | null {
  const parsed = parseDigitalReceipt(rawInputOrRef, fallbackMethod)
  const targetRef = parsed?.reference ?? normalizeReferenceCode(rawInputOrRef)
  if (!targetRef) return null

  const existing = records.find(
    (rec) => normalizeReferenceCode(rec.reference) === targetRef,
  )
  return existing ? { reference: targetRef, existing } : null
}
