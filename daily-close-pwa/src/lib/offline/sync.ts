import { ApiError, apiRequest, asArray, asRecord, readText, type JsonRecord } from '../api.ts'
import {
  getOutbox,
  recordUsedDigitalReferences,
  updateOutbox,
  updateUsedDigitalReference,
  type OutboxOperation,
  type PendingReceiptVerification,
} from './database.ts'

export interface SyncDependencies {
  isOnline: () => boolean
  getOutbox: () => Promise<OutboxOperation[]>
  updateOutbox: (operation: OutboxOperation) => Promise<void>
  recordUsedDigitalReferences: typeof recordUsedDigitalReferences
  updateUsedDigitalReference: typeof updateUsedDigitalReference
  request: <T = unknown>(path: string, options?: RequestInit) => Promise<T>
}

const defaultDeps: SyncDependencies = {
  isOnline: () => (typeof navigator === 'undefined' ? true : navigator.onLine),
  getOutbox,
  updateOutbox,
  recordUsedDigitalReferences,
  updateUsedDigitalReference,
  request: (path, options) => apiRequest(path, options),
}

let activeSync: Promise<{ synced: number; remaining: number; pendingVerification: number }> | null = null

export function syncOutbox(deps: SyncDependencies = defaultDeps) {
  if (deps === defaultDeps && activeSync) return activeSync
  const run = runSyncOutbox(deps)
  if (deps === defaultDeps) {
    activeSync = run.finally(() => { activeSync = null })
    return activeSync
  }
  return run
}

export async function runSyncOutbox(deps: SyncDependencies = defaultDeps) {
  if (!deps.isOnline()) {
    const queue = await deps.getOutbox()
    return {
      synced: 0,
      remaining: queue.filter((item) => item.status !== 'synced').length,
      pendingVerification: queue.filter((item) => item.status === 'pending_verification').length,
    }
  }

  const queue = await deps.getOutbox()
  const operations = queue.filter(
    (item) =>
      item.status === 'pending' ||
      item.status === 'pending_verification' ||
      item.status === 'error' ||
      item.status === 'syncing',
  )
  let synced = 0

  for (const operation of operations) {
    const alreadySubmitted = operation.status === 'pending_verification' && operation.serverResult != null
    const syncing: OutboxOperation = { ...operation, status: 'syncing', error: undefined }
    await deps.updateOutbox(syncing)

    try {
      const primaryResult = alreadySubmitted
        ? operation.serverResult
        : await postOperation(operation, deps)

      const pendingVerifications = operation.pendingVerifications ?? []
      if (!pendingVerifications.length) {
        await deps.updateOutbox({
          ...syncing,
          status: 'synced',
          serverResult: primaryResult,
          syncedAt: new Date().toISOString(),
        })
        synced += 1
        continue
      }

      // Reconcile offline-scanned digital receipts against /api/v1/payments/verify-digital
      const primaryRecord = asRecord(primaryResult)
      const checkoutPaymentLines = asArray(primaryRecord, 'paymentLines')
      const repaymentLineId = readText(primaryRecord, 'paymentLineId', 'repaymentId')
      const updatedVerifications: PendingReceiptVerification[] = []
      let hasTransientNetworkDrop = false
      let duplicateError: string | null = null

      for (const item of pendingVerifications) {
        if (item.status === 'verified') {
          updatedVerifications.push(item)
          continue
        }

        const matchedLine = checkoutPaymentLines.find((entry) => {
          const r = asRecord(entry)
          const ref = readText(r, 'reference')?.toUpperCase()
          return ref === item.reference.toUpperCase()
        })
        const paymentLineId =
          item.paymentLineId ??
          (matchedLine ? readText(asRecord(matchedLine), 'paymentLineId') : undefined) ??
          (operation.kind === 'repayment' ? repaymentLineId : undefined) ??
          undefined

        try {
          const verifyResp = await deps.request('/api/v1/payments/verify-digital', {
            method: 'POST',
            body: JSON.stringify({
              receiptTextOrReference: item.rawText || item.reference,
              expectedAmountEtb: item.expectedAmountEtb,
              ...(paymentLineId ? { paymentLineId } : {}),
            }),
          })
          const vr = asRecord(verifyResp)
          const level = (readText(vr, 'evidenceLevel') ?? 'L4').toUpperCase()
          const nextStatus = level === 'L2' || level === 'L1' ? 'verified' : 'unverified_pending'
          await deps.updateUsedDigitalReference(item.reference, {
            status: nextStatus,
            paymentLineId: readText(vr, 'paymentLineId') ?? paymentLineId,
          })
          updatedVerifications.push({
            ...item,
            status: nextStatus,
            paymentLineId: readText(vr, 'paymentLineId') ?? paymentLineId,
            evidenceLevel: level,
            message: readText(vr, 'warning') ?? undefined,
          })
        } catch (verifyErr) {
          if (verifyErr instanceof ApiError && verifyErr.status === 0) {
            hasTransientNetworkDrop = true
            updatedVerifications.push(item)
          } else if (verifyErr instanceof ApiError && verifyErr.status === 409) {
            duplicateError = verifyErr.message
            await deps.updateUsedDigitalReference(item.reference, {
              status: 'duplicate_blocked',
              paymentLineId,
            })
            updatedVerifications.push({
              ...item,
              status: 'duplicate_blocked',
              paymentLineId,
              message: verifyErr.message,
            })
          } else {
            const msg = verifyErr instanceof Error ? verifyErr.message : 'Receipt verification pending'
            await deps.updateUsedDigitalReference(item.reference, {
              status: 'unverified_pending',
              paymentLineId,
            })
            updatedVerifications.push({
              ...item,
              status: 'unverified_pending',
              paymentLineId,
              evidenceLevel: 'L4',
              message: msg,
            })
          }
        }
      }

      if (duplicateError) {
        await deps.updateOutbox({
          ...syncing,
          status: 'error',
          serverResult: primaryResult,
          pendingVerifications: updatedVerifications,
          error: duplicateError,
        })
      } else if (hasTransientNetworkDrop) {
        await deps.updateOutbox({
          ...syncing,
          status: 'pending_verification',
          serverResult: primaryResult,
          pendingVerifications: updatedVerifications,
        })
        break
      } else {
        await deps.updateOutbox({
          ...syncing,
          status: 'synced',
          serverResult: primaryResult,
          pendingVerifications: updatedVerifications,
          syncedAt: new Date().toISOString(),
        })
        synced += 1
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Synchronization failed.'
      const isNetworkDrop = error instanceof ApiError && error.status === 0
      const isDuplicateRefConflict =
        error instanceof ApiError &&
        error.status === 409 &&
        (message.toLowerCase().includes('already been verified') || message.toLowerCase().includes('duplicate'))

      if (isDuplicateRefConflict && operation.pendingVerifications?.length) {
        for (const pv of operation.pendingVerifications) {
          await deps.updateUsedDigitalReference(pv.reference, { status: 'duplicate_blocked' })
        }
      }

      await deps.updateOutbox({
        ...syncing,
        status: isNetworkDrop ? (operation.status === 'pending_verification' ? 'pending_verification' : 'pending') : 'error',
        error: isNetworkDrop ? undefined : message,
      })
      if (isNetworkDrop) break
    }
  }

  const remainingQueue = await deps.getOutbox()
  return {
    synced,
    remaining: remainingQueue.filter((item) => item.status !== 'synced').length,
    pendingVerification: remainingQueue.filter((item) => item.status === 'pending_verification').length,
  }
}

async function postOperation(operation: OutboxOperation, deps: SyncDependencies) {
  const payload = operation.payload as JsonRecord
  if (operation.kind === 'checkout') return deps.request('/api/v1/pos/checkout', { method: 'POST', body: JSON.stringify(payload) })
  if (operation.kind === 'repayment') return deps.request('/api/v1/credits/repayments', { method: 'POST', body: JSON.stringify(payload) })
  return deps.request('/api/v1/expenses', { method: 'POST', body: JSON.stringify(payload) })
}
