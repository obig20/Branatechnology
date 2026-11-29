'use client'

import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, HardDrive, Languages, RefreshCw, ShieldCheck, Smartphone, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { EmptyState, PageIntro, Panel, StatusChip } from '@/components/shared'
import { exportOutboxJson, getOutbox, importOutbox, parseOutboxBackup, type OutboxOperation } from '@/lib/offline/database'
import { t, type Language } from '@/lib/i18n'

type StorageHealth = { persisted: boolean; lowSpace: boolean }

export function SettingsView({ language, onLanguageChange, onSync, isSyncing, isOnline }: {
  language: Language; onLanguageChange: (language: Language) => void; onSync: () => void; isSyncing: boolean; isOnline: boolean
}) {
  const queryClient = useQueryClient()
  const fileInput = useRef<HTMLInputElement>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [storageHealth, setStorageHealth] = useState<StorageHealth>({ persisted: true, lowSpace: false })
  const outbox = useQuery({ queryKey: ['offline-outbox'], queryFn: getOutbox, refetchInterval: 8_000 })

  useEffect(() => {
    let active = true
    async function checkStorage() {
      if (typeof navigator === 'undefined' || !navigator.storage) return
      try {
        const persisted = typeof navigator.storage.persisted === 'function' ? await navigator.storage.persisted() : true
        const estimate = typeof navigator.storage.estimate === 'function' ? await navigator.storage.estimate() : null
        const freeBytes = estimate && estimate.quota != null && estimate.usage != null ? estimate.quota - estimate.usage : Infinity
        if (active) setStorageHealth({ persisted, lowSpace: freeBytes < 50 * 1024 * 1024 })
      } catch {
        // Ignore browsers blocking storage estimation
      }
    }
    void checkStorage()
    return () => { active = false }
  }, [])

  const operations = outbox.data ?? []
  const pending = operations.filter((item) => item.status !== 'synced')
  const lastSynced = operations.filter((item) => item.status === 'synced').sort((a, b) => (b.syncedAt ?? '').localeCompare(a.syncedAt ?? ''))[0]

  async function downloadBackup() {
    setBusy(true)
    try {
      const json = await exportOutboxJson()
      const url = URL.createObjectURL(new Blob([json], { type: 'application/json' }))
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `dailyclose-outbox-${new Date().toISOString().slice(0, 10)}.json`
      anchor.click()
      URL.revokeObjectURL(url)
      setMessage('Offline outbox backup downloaded. Store it somewhere private.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not export the outbox.')
    } finally {
      setBusy(false)
    }
  }

  async function handleImport(file?: File) {
    if (!file) return
    setBusy(true)
    try {
      const raw = await file.text()
      const imported = await importOutbox(parseOutboxBackup(raw))
      await queryClient.invalidateQueries({ queryKey: ['offline-outbox'] })
      setMessage(`${imported} operation${imported === 1 ? '' : 's'} imported. Existing idempotency keys were not duplicated.`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not import this backup.')
    } finally {
      setBusy(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  return (
    <div className="view-stack">
      <PageIntro title={t('settings', language)} description="Keep your language, offline queue, and device recovery controls close at hand." />
      {message && <div className="inline-alert" role="status">{message}<button onClick={() => setMessage(null)} aria-label="Dismiss message">×</button></div>}
      <Panel className="settings-card">
        <div className="settings-icon"><Languages /></div>
        <div className="settings-copy"><h2>{t('language', language)}</h2><p>English and Amharic are available across the workspace.</p></div>
        <div className="language-switch"><button className={language === 'en' ? 'selected' : ''} onClick={() => onLanguageChange('en')}>English</button><button className={language === 'am' ? 'selected' : ''} onClick={() => onLanguageChange('am')}>አማርኛ</button></div>
      </Panel>
      <Panel className="settings-card">
        <div className="settings-icon"><HardDrive /></div>
        <div className="settings-copy"><h2>{t('outboxBackup', language)}</h2><p>{pending.length} pending · {operations.filter((item) => item.status === 'synced').length} confirmed on this device</p>{lastSynced && <small>Last server confirmation {new Date(lastSynced.syncedAt ?? '').toLocaleString(language === 'am' ? 'am-ET' : 'en-ET')}</small>}</div>
        <div className="settings-status"><StatusChip tone={isOnline ? 'good' : 'warning'}>{isOnline ? t('online', language) : t('offline', language)}</StatusChip><Button variant="outline" onClick={onSync} disabled={!isOnline || isSyncing}><RefreshCw data-icon="inline-start" />{isSyncing ? 'Syncing…' : t('retrySync', language)}</Button></div>
      </Panel>
      {storageHealth.lowSpace ? (
        <Panel className="settings-note">
          <HardDrive />
          <div>
            <strong>Low device storage (&lt; 50 MB free)</strong>
            <p>Sync queued sales now and export an offline JSON backup before clearing browser cache.</p>
          </div>
        </Panel>
      ) : !storageHealth.persisted && (
        <Panel className="settings-note">
          <Smartphone />
          <div>
            <strong>Install App to Home Screen to lock permanent offline storage</strong>
            <p>In Chrome or Safari menu, tap &ldquo;Add to Home Screen&rdquo; so your device keeps offline sales safe long-term.</p>
          </div>
        </Panel>
      )}
      <Panel className="backup-panel">
        <div className="panel-heading"><div><p className="eyebrow">DEVICE RECOVERY</p><h2>Protect pending work</h2></div><ShieldCheck /></div>
        <p>Only offline transactions are in this backup. Passwords and access tokens are never exported. Importing skips duplicate idempotency keys and never overwrites existing records.</p>
        <div className="backup-actions"><Button variant="outline" onClick={() => void downloadBackup()} disabled={busy}><Download data-icon="inline-start" />{t('exportBackup', language)}</Button><Button variant="outline" onClick={() => fileInput.current?.click()} disabled={busy}><Upload data-icon="inline-start" />{t('importBackup', language)}</Button><input ref={fileInput} type="file" accept="application/json,.json" className="visually-hidden" aria-label={t('importBackup', language)} onChange={(event) => void handleImport(event.target.files?.[0])} /></div>
        {pending.length ? <div className="outbox-list">{pending.slice(0, 8).map((operation) => <OutboxRow operation={operation} key={operation.id} />)}</div> : <EmptyState title={t('noPending', language)} description="Offline operations appear here and remain saved until the server confirms them." />}
      </Panel>
      <Panel className="settings-note"><ShieldCheck /><div><strong>Privacy on this device</strong><p>Offline sales and the last synchronized catalog are stored in IndexedDB. Passwords are never saved locally.</p></div></Panel>
    </div>
  )
}

function OutboxRow({ operation }: { operation: OutboxOperation }) {
  const label = operation.kind === 'checkout' ? 'Sale' : operation.kind === 'repayment' ? 'Credit repayment' : 'Expense'
  const tone = operation.status === 'error' ? 'danger' : operation.status === 'syncing' ? 'warning' : 'neutral'
  return <div className="outbox-row"><span><strong>{label}</strong><small>{new Date(operation.createdAt).toLocaleString()}</small>{operation.error && <small className="field-error">{operation.error}</small>}</span><StatusChip tone={tone}>{operation.status === 'error' ? 'Sync error' : operation.status}</StatusChip></div>
}
