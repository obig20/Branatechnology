import { openDB, type DBSchema, type IDBPDatabase } from 'idb'
import { normalizeReferenceCode, parseDigitalReceipt } from './receipt-parser.ts'

export type OutboxKind = 'checkout' | 'repayment' | 'expense'
export type OutboxStatus = 'pending' | 'pending_verification' | 'syncing' | 'error' | 'synced'
export type DigitalReferenceStatus =
  | 'pending_verification'
  | 'verified'
  | 'unverified_pending'
  | 'duplicate_blocked'

export interface PendingReceiptVerification {
  paymentMethod: string
  reference: string
  rawText: string
  expectedAmountEtb: number
  status: DigitalReferenceStatus
  paymentLineId?: string
  evidenceLevel?: string
  message?: string
}

export interface OutboxOperation {
  id: string
  kind: OutboxKind
  idempotencyKey: string
  createdAt: string
  payload: Record<string, unknown>
  status: OutboxStatus
  pendingVerifications?: PendingReceiptVerification[]
  error?: string
  serverResult?: unknown
  syncedAt?: string
}

export interface UsedReferenceRecord {
  reference: string
  provider: string
  amountSantim?: number
  operationId: string
  status: DigitalReferenceStatus
  paymentLineId?: string
  createdAt: string
  updatedAt: string
}

interface CatalogCache {
  id: 'latest'
  value: unknown
  savedAt: string
}

interface DailyCloseDatabase extends DBSchema {
  catalog: { key: string; value: CatalogCache }
  outbox: { key: string; value: OutboxOperation; indexes: { 'by-status': OutboxStatus; 'by-created': string } }
  used_references: { key: string; value: UsedReferenceRecord; indexes: { 'by-status': DigitalReferenceStatus } }
}

let databasePromise: Promise<IDBPDatabase<DailyCloseDatabase>> | null = null

function database() {
  if (!databasePromise) {
    databasePromise = openDB<DailyCloseDatabase>('dailyclose-offline', 2, {
      upgrade(db) {
        if (!db.objectStoreNames.contains('catalog')) db.createObjectStore('catalog', { keyPath: 'id' })
        if (!db.objectStoreNames.contains('outbox')) {
          const outbox = db.createObjectStore('outbox', { keyPath: 'id' })
          outbox.createIndex('by-status', 'status')
          outbox.createIndex('by-created', 'createdAt')
        }
        if (!db.objectStoreNames.contains('used_references')) {
          const refs = db.createObjectStore('used_references', { keyPath: 'reference' })
          refs.createIndex('by-status', 'status')
        }
      },
    })
  }
  return databasePromise
}

export async function saveCatalog(value: unknown) {
  const db = await database()
  await db.put('catalog', { id: 'latest', value, savedAt: new Date().toISOString() })
}

export async function readCatalog() {
  const db = await database()
  return (await db.get('catalog', 'latest'))?.value ?? null
}

export async function enqueueOperation(input: Omit<OutboxOperation, 'id' | 'status' | 'createdAt'>) {
  const db = await database()
  const all = await db.getAll('outbox')
  const existing = all.find((item) => item.idempotencyKey === input.idempotencyKey)
  if (existing) return existing

  const operation: OutboxOperation = {
    ...input,
    id: crypto.randomUUID(),
    createdAt: new Date().toISOString(),
    status: 'pending',
  }
  await db.put('outbox', operation)
  return operation
}

export async function getOutbox() {
  const db = await database()
  return (await db.getAll('outbox')).sort((a, b) => a.createdAt.localeCompare(b.createdAt))
}

export async function updateOutbox(operation: OutboxOperation) {
  const db = await database()
  await db.put('outbox', operation)
}

export async function getUsedDigitalReferences() {
  const db = await database()
  return db.getAll('used_references')
}

export async function checkLocalDuplicateReference(
  rawReferenceOrText: string,
): Promise<UsedReferenceRecord | null> {
  const parsed = parseDigitalReceipt(rawReferenceOrText)
  const targetRef = parsed?.reference ?? normalizeReferenceCode(rawReferenceOrText)
  if (!targetRef) return null

  const db = await database()
  const direct = await db.get('used_references', targetRef)
  if (direct) return direct

  const allOutbox = await db.getAll('outbox')
  for (const op of allOutbox) {
    if (op.status === 'error') continue
    const refs: string[] = []
    if (Array.isArray(op.pendingVerifications)) {
      for (const pv of op.pendingVerifications) {
        if (pv.reference) refs.push(normalizeReferenceCode(pv.reference))
      }
    }
    const payload = op.payload ?? {}
    if (typeof payload.reference === 'string' && payload.reference.trim()) {
      const pRef = parseDigitalReceipt(payload.reference)?.reference ?? normalizeReferenceCode(payload.reference)
      if (pRef) refs.push(pRef)
    }
    if (Array.isArray(payload.tenders)) {
      for (const tender of payload.tenders) {
        if (tender && typeof tender === 'object' && typeof (tender as Record<string, unknown>).reference === 'string') {
          const tRefRaw = String((tender as Record<string, unknown>).reference)
          const tRef = parseDigitalReceipt(tRefRaw)?.reference ?? normalizeReferenceCode(tRefRaw)
          if (tRef) refs.push(tRef)
        }
      }
    }
    if (refs.includes(targetRef)) {
      return {
        reference: targetRef,
        provider: parsed?.provider ?? 'unknown',
        operationId: op.id,
        status: op.status === 'synced' ? 'verified' : 'pending_verification',
        createdAt: op.createdAt,
        updatedAt: op.createdAt,
      }
    }
  }
  return null
}

export async function recordUsedDigitalReferences(
  entries: Array<{
    reference: string
    provider: string
    amountSantim?: number
    operationId: string
    status?: DigitalReferenceStatus
    paymentLineId?: string
  }>,
) {
  if (!entries.length) return
  const db = await database()
  const now = new Date().toISOString()
  for (const entry of entries) {
    const ref = entry.reference.trim().toUpperCase()
    if (!ref) continue
    const existing = await db.get('used_references', ref)
    await db.put('used_references', {
      reference: ref,
      provider: entry.provider,
      amountSantim: entry.amountSantim ?? existing?.amountSantim,
      operationId: entry.operationId,
      status: entry.status ?? existing?.status ?? 'pending_verification',
      paymentLineId: entry.paymentLineId ?? existing?.paymentLineId,
      createdAt: existing?.createdAt ?? now,
      updatedAt: now,
    })
  }
}

export async function updateUsedDigitalReference(
  reference: string,
  updates: Partial<Omit<UsedReferenceRecord, 'reference' | 'createdAt'>>,
) {
  const ref = reference.trim().toUpperCase()
  if (!ref) return
  const db = await database()
  const existing = await db.get('used_references', ref)
  const now = new Date().toISOString()
  await db.put('used_references', {
    reference: ref,
    provider: updates.provider ?? existing?.provider ?? 'unknown',
    amountSantim: updates.amountSantim ?? existing?.amountSantim,
    operationId: updates.operationId ?? existing?.operationId ?? 'unknown',
    status: updates.status ?? existing?.status ?? 'pending_verification',
    paymentLineId: updates.paymentLineId ?? existing?.paymentLineId,
    createdAt: existing?.createdAt ?? now,
    updatedAt: now,
  })
}

export async function importOutbox(value: unknown) {
  if (!Array.isArray(value)) throw new Error('The backup must contain an array of offline operations.')
  if (value.length > 5000) throw new Error('This backup contains too many operations to import at once.')

  const supported = new Set<OutboxKind>(['checkout', 'repayment', 'expense'])
  const db = await database()
  const imported: OutboxOperation[] = []
  const all = await db.getAll('outbox')
  const existingKeys = new Set(all.map((item) => item.idempotencyKey))

  for (const raw of value) {
    if (!raw || typeof raw !== 'object') continue
    const candidate = raw as Partial<OutboxOperation>
    if (!candidate.kind || !supported.has(candidate.kind) || !candidate.idempotencyKey || !candidate.payload || typeof candidate.payload !== 'object') continue
    const payload = candidate.payload as Record<string, unknown>
    if (payload.idempotencyKey !== candidate.idempotencyKey || existingKeys.has(candidate.idempotencyKey)) continue

    const candidateDate = typeof candidate.createdAt === 'string' ? new Date(candidate.createdAt) : null
    const createdAt = candidateDate && Number.isFinite(candidateDate.getTime()) ? candidateDate.toISOString() : new Date().toISOString()
    const operation: OutboxOperation = {
      id: crypto.randomUUID(),
      kind: candidate.kind,
      idempotencyKey: candidate.idempotencyKey,
      createdAt,
      payload,
      status: 'pending',
    }
    await db.put('outbox', operation)
    existingKeys.add(operation.idempotencyKey)
    imported.push(operation)
  }
  return imported.length
}

export async function exportOutboxJson() {
  const operations = (await getOutbox())
    .filter((operation) => operation.status !== 'synced')
    .map(({ kind, idempotencyKey, createdAt, payload }) => ({ kind, idempotencyKey, createdAt, payload, status: 'pending' as const }))
  return JSON.stringify({ format: 'dailyclose-outbox-v1', exportedAt: new Date().toISOString(), operations }, null, 2)
}

export function parseOutboxBackup(raw: string) {
  const parsed: unknown = JSON.parse(raw)
  if (parsed && typeof parsed === 'object' && 'operations' in parsed) {
    return (parsed as { operations: unknown }).operations
  }
  return parsed
}
