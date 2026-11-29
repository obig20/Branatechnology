export type JsonRecord = Record<string, unknown>

export class ApiError extends Error {
  status: number
  payload: unknown

  constructor(message: string, status: number, payload?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.payload = payload
  }
}

const TOKEN_KEY = 'dailyclose-token'
const LEGACY_TOKEN_KEY = 'dailyclose-access-token'

export function getAccessToken() {
  if (typeof window === 'undefined') return null
  return window.localStorage.getItem(TOKEN_KEY) ?? window.sessionStorage.getItem(LEGACY_TOKEN_KEY)
}

export function setAccessToken(token: string | null) {
  if (typeof window === 'undefined') return
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token)
    window.sessionStorage.setItem(LEGACY_TOKEN_KEY, token)
  } else {
    window.localStorage.removeItem(TOKEN_KEY)
    window.sessionStorage.removeItem(LEGACY_TOKEN_KEY)
  }
}

function tokenFrom(value: unknown): string | null {
  if (!value || typeof value !== 'object') return null
  const record = value as JsonRecord
  const nested = record.data && typeof record.data === 'object' ? (record.data as JsonRecord) : record
  const token = nested.accessToken ?? nested.access_token ?? nested.token
  return typeof token === 'string' && token.length > 0 ? token : null
}

export function storeTokenFromResponse(value: unknown) {
  const token = tokenFrom(value)
  if (token) setAccessToken(token)
  return token
}

type ApiRequestOptions = RequestInit & { anonymous?: boolean }

const API_BASE = ((import.meta as { env?: Record<string, string | undefined> }).env?.VITE_API_BASE_URL ?? '')
  .trim()
  .replace(/\/+$/, '')

export async function apiRequest<T = unknown>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { anonymous = false, ...init } = options
  if (!path.startsWith('/api/v1/')) throw new Error('API requests must use the /api/v1/ contract.')
  const headers = new Headers(init.headers)
  const isFormData = typeof FormData !== 'undefined' && init.body instanceof FormData
  if (init.body && !isFormData && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  const token = anonymous ? null : getAccessToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers, credentials: 'include' })
  } catch (error) {
    if (error instanceof TypeError) throw new ApiError('Network unavailable. Your changes have not been sent.', 0)
    throw error
  }

  const contentType = response.headers.get('content-type') ?? ''
  const payload = response.status === 204
    ? null
    : contentType.includes('application/json')
      ? await response.json().catch(() => null)
      : await response.text().catch(() => '')

  if (!response.ok) {
    const body = payload && typeof payload === 'object' ? payload as JsonRecord : null
    const htmlResponse = typeof payload === 'string' && /^\s*(?:<!doctype html|<html\b)/i.test(payload)
    const textMessage = typeof payload === 'string' && payload.trim() && !htmlResponse ? payload.trim().slice(0, 500) : null
    const message = typeof body?.message === 'string'
      ? body.message
      : typeof body?.detail === 'string'
        ? body.detail
        : typeof body?.error === 'string'
          ? body.error
          : htmlResponse
            ? 'The shop API is not available at /api/v1 on this host.'
            : response.status === 409
              ? 'This operation was already received by the server.'
              : textMessage
                ? textMessage
                : `Request failed (${response.status}).`
    throw new ApiError(message, response.status, payload)
  }

  return payload as T
}

export function unwrapData(value: unknown): unknown {
  if (value && typeof value === 'object' && 'data' in value) {
    return (value as JsonRecord).data
  }
  return value
}

export function asRecord(value: unknown): JsonRecord {
  const unwrapped = unwrapData(value)
  return unwrapped && typeof unwrapped === 'object' && !Array.isArray(unwrapped)
    ? unwrapped as JsonRecord
    : {}
}

export function asArray(value: unknown, ...keys: string[]): unknown[] {
  const record = asRecord(value)
  for (const key of keys) {
    const candidate = record[key]
    if (Array.isArray(candidate)) return candidate
  }
  const unwrapped = unwrapData(value)
  return Array.isArray(unwrapped) ? unwrapped : []
}

export function readText(record: JsonRecord, ...keys: string[]): string | null {
  for (const key of keys) {
    const value = record[key]
    if (typeof value === 'string' && value.trim()) return value
  }
  return null
}

export function readNumber(record: JsonRecord, ...keys: string[]): number | null {
  for (const key of keys) {
    const value = record[key]
    if (typeof value === 'number' && Number.isFinite(value)) return value
    if (typeof value === 'string' && value.trim() && Number.isFinite(Number(value))) return Number(value)
  }
  return null
}

export function formatEtb(value: number | null | undefined, language: 'en' | 'am' = 'en') {
  if (value == null || !Number.isFinite(value)) return '—'
  return new Intl.NumberFormat(language === 'am' ? 'am-ET' : 'en-ET', {
    style: 'currency',
    currency: 'ETB',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value)
}

export function formatShortDate(value: string | number | Date, language: 'en' | 'am' = 'en') {
  const date = value instanceof Date ? value : new Date(value)
  if (!Number.isFinite(date.getTime())) return '—'
  return new Intl.DateTimeFormat(language === 'am' ? 'am-ET' : 'en-ET', {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(date)
}

export function formatDualCalendar(date = new Date(), language: 'en' | 'am' = 'en') {
  const gregorian = new Intl.DateTimeFormat(language === 'am' ? 'am-ET' : 'en-ET', {
    dateStyle: 'medium',
  }).format(date)
  try {
    const ethiopian = new Intl.DateTimeFormat(language === 'am' ? 'am-ET-u-ca-ethiopic' : 'en-ET-u-ca-ethiopic', {
      dateStyle: 'medium',
    }).format(date)
    return `${gregorian} · ${ethiopian}`
  } catch {
    return gregorian
  }
}

export function getErrorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}

export function getApiStatus(error: unknown) {
  return error instanceof ApiError ? error.status : null
}
