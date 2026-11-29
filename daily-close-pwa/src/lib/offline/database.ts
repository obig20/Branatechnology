import { openDB, type DBSchema, type IDBPDatabase } from 'idb'

export type OutboxKind = 'checkout' | 'repayment' | 'expense'
export type OutboxStatus = 'pending' | 'syncing' | 'error' | 'synced'

export interface OutboxOperation {
  id: string
  kind: OutboxKind
  idempotencyKey: string
  createdAt: string
  payload: Record<string, unknown>
  status: OutboxStatus
  error?: string
  serverResult?: unknown
  syncedAt?: string
}

interface CatalogCache {
  id: 'latest'
  value: unknown
  savedAt: string
}

interface DailyCloseDatabase extends DBSchema {
  catalog: { key: string; value: CatalogCache }
  outbox: { key: string; value: OutboxOperation; indexes: { 'by-status': OutboxStatus; 'by-created': string } }
}

let databasePromise: Promise<IDBPDatabase<DailyCloseDatabase>> | null = null

function database() {
  if (!databasePromise) {
    databasePromise = openDB<DailyCloseDatabase>('dailyclose-offline', 1, {
      upgrade(db) {
        if (!db.objectStoreNames.contains('catalog')) db.createObjectStore('catalog', { keyPath: 'id' })
        if (!db.objectStoreNames.contains('outbox')) {
          const outbox = db.createObjectStore('outbox', { keyPath: 'id' })
          outbox.createIndex('by-status', 'status')
          outbox.createIndex('by-created', 'createdAt')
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
