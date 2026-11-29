import { apiRequest, type JsonRecord } from '@/lib/api'
import { getOutbox, updateOutbox, type OutboxOperation } from '@/lib/offline/database'

let activeSync: Promise<{ synced: number; remaining: number }> | null = null

export function syncOutbox() {
  if (activeSync) return activeSync
  activeSync = runSyncOutbox().finally(() => { activeSync = null })
  return activeSync
}

async function runSyncOutbox() {
  if (typeof navigator !== 'undefined' && !navigator.onLine) {
    return { synced: 0, remaining: (await getOutbox()).filter((item) => item.status !== 'synced').length }
  }

  const queue = await getOutbox()
  const operations = queue.filter((item) => item.status === 'pending' || item.status === 'error' || item.status === 'syncing')
  let synced = 0

  for (const operation of operations) {
    const syncing: OutboxOperation = { ...operation, status: 'syncing', error: undefined }
    await updateOutbox(syncing)
    try {
      const result = await postOperation(operation)
      await updateOutbox({
        ...syncing,
        status: 'synced',
        serverResult: result,
        syncedAt: new Date().toISOString(),
      })
      synced += 1
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Synchronization failed.'
      await updateOutbox({ ...syncing, status: 'error', error: message })
      break
    }
  }

  const remaining = (await getOutbox()).filter((item) => item.status !== 'synced').length
  return { synced, remaining }
}

async function postOperation(operation: OutboxOperation) {
  const payload = operation.payload as JsonRecord
  if (operation.kind === 'checkout') return apiRequest('/api/v1/pos/checkout', { method: 'POST', body: JSON.stringify(payload) })
  if (operation.kind === 'repayment') return apiRequest('/api/v1/credits/repayments', { method: 'POST', body: JSON.stringify(payload) })
  return apiRequest('/api/v1/expenses', { method: 'POST', body: JSON.stringify(payload) })
}
