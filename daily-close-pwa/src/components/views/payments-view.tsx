'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgeCheck, Camera, CircleAlert, RefreshCw, ScanLine } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, PageIntro, Panel, ScannerPanel, StatusChip } from '@/components/shared'
import { apiRequest, asArray, asRecord, formatEtb, formatShortDate, getApiStatus, readNumber, readText } from '@/lib/api'
import { t, type Language } from '@/lib/i18n'

const SAMPLE_TELEBIRR_127 = 'Dear Customer, you have received ETB 850.00 from Tigist Alemu (0911456789) on 29/11/2026 14:18. Transaction ID: BTL99887766. Your new Telebirr balance is ETB 14,200.00.'
const SAMPLE_CBE_SMS = 'Dear Customer, Your account 1000123456789 has been Credited with ETB 2,400.00 on 29/11/2026 by Abebe Kebede Ref: FT26333ABCD9. Your Current Balance is ETB 35,400.00.'

export function PaymentsView({ language, canAudit }: { language: Language; canAudit: boolean }) {
  const queryClient = useQueryClient()
  const [receipt, setReceipt] = useState('')
  const [expectedAmount, setExpectedAmount] = useState('')
  const [selectedPaymentLineId, setSelectedPaymentLineId] = useState('')
  const [showScanner, setShowScanner] = useState(false)
  const [result, setResult] = useState<Record<string, unknown> | null>(null)

  const queue = useQuery({ queryKey: ['payment-verification-queue'], queryFn: () => apiRequest('/api/v1/payments/unverified-queue'), retry: false })
  const audit = useQuery({ queryKey: ['payment-leakage-audit'], queryFn: () => apiRequest('/api/v1/payments/digital-leakage-audit'), enabled: canAudit, retry: false })

  const verify = useMutation({
    mutationFn: () => apiRequest('/api/v1/payments/verify-digital', {
      method: 'POST',
      body: JSON.stringify({
        receiptTextOrReference: receipt.trim(),
        ...(expectedAmount && Number.isFinite(Number(expectedAmount)) ? { expectedAmountEtb: Number(expectedAmount) } : {}),
        ...(selectedPaymentLineId ? { paymentLineId: selectedPaymentLineId } : {}),
      }),
    }),
    onSuccess: async (response) => {
      setResult(asRecord(response))
      await queryClient.invalidateQueries({ queryKey: ['payment-verification-queue'] })
      await queryClient.invalidateQueries({ queryKey: ['payment-leakage-audit'] })
    },
  })

  const handleScan = useCallback((value: string) => { setReceipt(value); setShowScanner(false) }, [])
  const closeScanner = useCallback(() => setShowScanner(false), [])

  if (queue.isPending) return <LoadingState label="Loading receipts awaiting review…" />
  if (queue.isError) return <><PageIntro title={t('payments', language)} /><ErrorState error={queue.error} onRetry={() => void queue.refetch()} /></>

  const queuedItems = asArray(queue.data, 'items', 'payments', 'receipts', 'queue')
  const level = readText(result ?? {}, 'evidenceLevel', 'verificationLevel', 'level', 'status')?.toUpperCase()
  const tone = level === 'L2' ? 'good' : level === 'L4' || level === 'PENDING' ? 'warning' : level === 'DUPLICATE' ? 'danger' : 'neutral'
  const auditRecord = asRecord(audit.data)

  return (
    <div className="view-stack">
      <PageIntro title={t('payments', language)} description="Verify digital receipts before they are counted in your ledger." />
      <Panel className="verify-panel">
        <div className="verify-copy">
          <span className="verify-mark"><ScanLine /></span>
          <span>
            <p className="eyebrow">RECEIPT CHECK</p>
            <h2>{t('verifyReceipt', language)}</h2>
            <small>Paste a 127 Telebirr or CBE SMS confirmation to promote L4 transfers to verified L2 evidence.</small>
          </span>
        </div>
        <div className="row-actions" style={{ justifyContent: 'flex-start', marginBottom: 10 }}>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => { setReceipt(SAMPLE_TELEBIRR_127); setExpectedAmount('850'); setSelectedPaymentLineId('') }}
          >
            Try 127 Telebirr SMS example
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => { setReceipt(SAMPLE_CBE_SMS); setExpectedAmount('2400'); setSelectedPaymentLineId('') }}
          >
            Try CBE SMS example
          </Button>
        </div>
        <form className="verify-form" onSubmit={(event) => { event.preventDefault(); setResult(null); if (receipt.trim()) verify.mutate() }}>
          <label className="form-field">
            <span>{t('receiptReference', language)}</span>
            <input value={receipt} onChange={(event) => { setReceipt(event.target.value); setSelectedPaymentLineId('') }} placeholder="Paste full 127 / CBE SMS or transaction reference" />
          </label>
          <label className="form-field">
            <span>Expected amount (ETB, optional)</span>
            <input type="number" min="0" step="0.01" value={expectedAmount} onChange={(event) => setExpectedAmount(event.target.value)} />
          </label>
          <Button type="button" variant="outline" onClick={() => setShowScanner(true)}><Camera data-icon="inline-start" />Scan</Button>
          <Button type="submit" disabled={verify.isPending || !receipt.trim()}>{verify.isPending ? 'Checking…' : t('verifyPayment', language)}</Button>
        </form>
        {verify.isError && (getApiStatus(verify.error) === 409
          ? <div className="verification-result verification-danger" role="alert"><span><CircleAlert /></span><div><strong>{t('duplicate', language)}</strong><p>This receipt was already submitted. No new payment was recorded.</p></div><StatusChip tone="danger">409 · Duplicate</StatusChip></div>
          : <p className="form-error" role="alert">{verify.error.message}</p>)}
        {result && (
          <div className={`verification-result verification-${tone}`} role="status">
            <span>{tone === 'good' ? <BadgeCheck /> : <CircleAlert />}</span>
            <div>
              <strong>{level ?? 'Server response'} · {readText(result, 'provider') ?? ''} {readText(result, 'reference') ?? ''}</strong>
              <p>
                {readText(result, 'warning', 'message', 'detail', 'description')
                  ?? (level === 'L2'
                    ? `${t('verified', language)} (${formatEtb(readNumber(result, 'amountEtb'), language)})`
                    : level === 'L4'
                      ? t('pending', language)
                      : 'Review the server response before recording this payment.')}
              </p>
            </div>
            <StatusChip tone={tone}>{level ?? 'Unclassified'}</StatusChip>
          </div>
        )}
      </Panel>

      <Panel className="table-panel">
        <div className="panel-heading"><div><p className="eyebrow">NEEDS ATTENTION</p><h2>{t('pendingVerification', language)}</h2></div><Button variant="ghost" size="sm" onClick={() => void queue.refetch()}><RefreshCw data-icon="inline-start" />Refresh</Button></div>
        {queuedItems.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Reference</th><th>Provider</th><th>Amount</th><th>Received</th><th>Status</th><th /></tr></thead>
              <tbody>
                {queuedItems.map((item, index) => {
                  const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                  const ref = readText(row, 'rawReference', 'sourceRef', 'receiptText', 'receiptReference', 'reference', 'transactionId') ?? ''
                  return (
                    <tr key={readText(row, 'paymentLineId', 'id', 'paymentId') ?? String(index)}>
                      <td className="table-primary">{ref || 'No reference'}</td>
                      <td>{readText(row, 'providerGuess', 'method', 'provider') ?? '—'}</td>
                      <td>{formatEtb(readNumber(row, 'amountEtb'), language)}</td>
                      <td>{formatShortDate(readText(row, 'createdAt', 'receivedAt', 'valueDate') ?? '', language)}</td>
                      <td><StatusChip tone="warning">{readText(row, 'evidenceLevel', 'verificationLevel', 'status') ?? 'L4 · unverified'}</StatusChip></td>
                      <td>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            setReceipt(ref)
                            setSelectedPaymentLineId(readText(row, 'paymentLineId', 'id') ?? '')
                            const amt = readNumber(row, 'amountEtb')
                            if (amt != null) setExpectedAmount(String(amt))
                          }}
                        >
                          Review
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title={t('noPending', language)} description="Unverified receipts returned by your server appear here." />}
      </Panel>

      {canAudit && (
        <Panel className="table-panel">
          <div className="panel-heading"><div><p className="eyebrow">OWNER REVIEW</p><h2>Digital payment leakage audit</h2></div><Button variant="ghost" size="sm" onClick={() => void audit.refetch()}><RefreshCw data-icon="inline-start" />Refresh</Button></div>
          {audit.isPending ? <LoadingState label="Loading payment audit…" /> : audit.isError ? <ErrorState error={audit.error} onRetry={() => void audit.refetch()} /> : (() => {
            const rows = asArray(audit.data, 'unverifiedLines', 'items', 'payments', 'audit', 'leakage')
            const totalVol = readNumber(auditRecord, 'totalDigitalVolumeEtb')
            const unverifiedVol = readNumber(auditRecord, 'unverifiedDigitalVolumeEtb')
            const riskPct = readNumber(auditRecord, 'leakageRiskRatePercent')
            return (
              <>
                {totalVol != null && (
                  <div className="repayment-balance" style={{ marginBottom: 12 }}>
                    <span>Total digital: <strong>{formatEtb(totalVol, language)}</strong></span>
                    <span>Unverified risk: <strong>{formatEtb(unverifiedVol, language)} ({riskPct ?? 0}%)</strong></span>
                  </div>
                )}
                {rows.length ? (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead><tr><th>Reference</th><th>Provider</th><th>Amount</th><th>Counterparty</th></tr></thead>
                      <tbody>
                        {rows.map((item, index) => {
                          const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                          return (
                            <tr key={readText(row, 'paymentLineId', 'id', 'paymentId') ?? String(index)}>
                              <td>{readText(row, 'rawReference', 'sourceRef', 'reference', 'paymentLineId') ?? '—'}</td>
                              <td>{readText(row, 'providerGuess', 'provider', 'method') ?? '—'}</td>
                              <td>{formatEtb(readNumber(row, 'amountEtb'), language)}</td>
                              <td>{readText(row, 'counterpartyName', 'counterpartyAccount') ?? '—'}</td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : <EmptyState title="No leakage flags returned" description="Audit results are supplied by your payment service." />}
              </>
            )
          })()}
        </Panel>
      )}
      {showScanner && <ScannerPanel onResult={handleScan} onClose={closeScanner} />}
    </div>
  )
}
