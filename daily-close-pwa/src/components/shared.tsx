'use client'

import { AlertCircle, CheckCircle2, LoaderCircle, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { getErrorMessage } from '@/lib/api'
import { startBarcodeScanner } from '@/lib/scanner/browser-scanner'

export function Panel({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <section className={`panel ${className}`}>{children}</section>
}

export function PageIntro({ eyebrow, title, description, action }: {
  eyebrow?: string
  title: string
  description?: string
  action?: React.ReactNode
}) {
  return (
    <div className="page-intro">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1>{title}</h1>
        {description && <p className="page-description">{description}</p>}
      </div>
      {action && <div className="page-intro-action">{action}</div>}
    </div>
  )
}

export function LoadingState({ label = 'Loading your account data…' }: { label?: string }) {
  return <div className="state-card" role="status"><LoaderCircle className="spin" aria-hidden="true" /><span>{label}</span></div>
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <div className="state-card state-error" role="alert">
      <AlertCircle aria-hidden="true" />
      <span>{getErrorMessage(error)}</span>
      <Button variant="outline" size="sm" onClick={onRetry}>Retry</Button>
    </div>
  )
}

export function EmptyState({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="empty-state">
      <span className="empty-mark" aria-hidden="true"><CheckCircle2 /></span>
      <strong>{title}</strong>
      {description && <span>{description}</span>}
      {action}
    </div>
  )
}

export function Modal({ title, onClose, children, wide = false }: {
  title: string
  onClose: () => void
  children: React.ReactNode
  wide?: boolean
}) {
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose()
    }}>
      <section className={`modal-card${wide ? ' modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-heading"><h2>{title}</h2><Button variant="ghost" size="icon" aria-label="Close dialog" onClick={onClose}><X /></Button></div>
        {children}
      </section>
    </div>
  )
}

export function useOnline() {
  const [online, setOnline] = useState(true)
  useEffect(() => {
    setOnline(navigator.onLine)
    const onOnline = () => setOnline(true)
    const onOffline = () => setOnline(false)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)
    return () => {
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
    }
  }, [])
  return online
}

export function ScannerPanel({ onResult, onClose }: { onResult: (value: string) => void; onClose: () => void }) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [cameraError, setCameraError] = useState(false)

  useEffect(() => {
    let stopped = false
    let stopControls: (() => void) | undefined
    if (!videoRef.current || !navigator.mediaDevices?.getUserMedia) {
      setCameraError(true)
      return
    }
    startBarcodeScanner(videoRef.current, (text) => {
      if (stopped) return
      onResult(text)
      onClose()
    }).then((controls) => {
      if (stopped) controls.stop()
      else stopControls = () => controls.stop()
    }).catch(() => setCameraError(true))

    return () => {
      stopped = true
      stopControls?.()
    }
  }, [onClose, onResult])

  return (
    <Modal title="Scan barcode or QR code" onClose={onClose}>
      <div className="scanner-frame">
        {cameraError ? <p className="scanner-error">Camera unavailable. Allow camera access or search for the product manually.</p> : <video ref={videoRef} autoPlay muted playsInline aria-label="Camera scanner" />}
      </div>
      <p className="form-hint">Barcode scanning uses your device camera. Camera data is not uploaded.</p>
    </Modal>
  )
}

export function StatusChip({ children, tone = 'neutral' }: { children: React.ReactNode; tone?: 'neutral' | 'good' | 'warning' | 'danger' }) {
  return <span className={`status-chip status-${tone}`}>{children}</span>
}
