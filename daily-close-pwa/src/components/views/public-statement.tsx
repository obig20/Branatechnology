'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { BadgeCheck, CircleDollarSign, Clock3, MessageCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { EmptyState, LoadingState } from '@/components/shared'
import { apiRequest, asArray, asRecord, formatEtb, formatShortDate, readNumber, readText } from '@/lib/api'
import { t } from '@/lib/i18n'

const DISPUTE_REASONS = [
  { code: 'WRONG_AMOUNT', label: 'Wrong amount / የተሳሳተ መጠን' },
  { code: 'ALREADY_PAID', label: 'Already paid / ቀድሞ ተከፍሏል' },
  { code: 'GOODS_RETURNED', label: 'Goods returned / እቃ ተመልሷል' },
  { code: 'UNRECOGNIZED', label: 'Unrecognized charge / ያልታወቀ ሂሳብ' },
  { code: 'OTHER', label: 'Other / ሌላ' },
] as const

export function PublicStatement({ retailerId, signature }: { retailerId: string; signature: string }) {
  const queryClient = useQueryClient()
  const [reasonCode, setReasonCode] = useState<(typeof DISPUTE_REASONS)[number]['code']>('WRONG_AMOUNT')
  const [disputeReason, setDisputeReason] = useState('')
  const [disputeStatus, setDisputeStatus] = useState('')
  const [confirmedLocal, setConfirmedLocal] = useState(false)

  const sigQuery = signature ? `?sig=${encodeURIComponent(signature)}` : ''
  const queryKey = ['public-balance', retailerId, signature]
  const statement = useQuery({
    queryKey,
    queryFn: () => apiRequest(`/api/v1/public/balances/${encodeURIComponent(retailerId)}${sigQuery}`, { anonymous: true }),
    enabled: Boolean(retailerId),
    retry: false,
  })
  const confirm = useMutation({
    mutationFn: () => apiRequest(`/api/v1/public/balances/${encodeURIComponent(retailerId)}/confirm${sigQuery}`, { method: 'POST', anonymous: true }),
    onSuccess: async () => {
      setConfirmedLocal(true)
      await queryClient.invalidateQueries({ queryKey })
    },
  })
  const submitDispute = useMutation({
    mutationFn: () => apiRequest(`/api/v1/public/balances/${encodeURIComponent(retailerId)}/dispute${sigQuery}`, {
      method: 'POST',
      anonymous: true,
      body: JSON.stringify({
        reason_code: reasonCode,
        explanation: disputeReason.trim() || 'Customer requested balance review via portal',
      }),
    }),
    onSuccess: () => {
      setDisputeStatus('Dispute submitted to the shop server. The owner will review it.')
      setDisputeReason('')
    },
  })

  if (statement.isPending) return <main className="public-statement-shell"><LoadingState label="Loading your secure statement…" /></main>
  if (statement.isError) return <PublicError title="We could not open this statement." description={statement.error.message} />

  const record = asRecord(statement.data)
  const balanceRecord = asRecord(record.balance)
  const retailer = asRecord(record.retailer ?? record.customer)
  const santim = readNumber(balanceRecord, 'balanceDueSantim', 'outstandingBalanceSantim') ?? readNumber(record, 'balanceDueSantim', 'outstandingBalanceSantim')
  const balance = santim != null
    ? santim / 100
    : readNumber(record, 'owed', 'balanceDueEtb', 'outstandingBalanceEtb', 'amountEtb')
      ?? readNumber(balanceRecord, 'owed', 'balanceDueEtb', 'outstandingBalanceEtb', 'amountEtb')
  const overdue = readNumber(record, 'overdue', 'overdueEtb')
  const transactions = asArray(record, 'transactions', 'history', 'items')
  const alreadyConfirmed = confirmedLocal || Boolean(record.confirmedAt || record.isConfirmed || record.confirmed)
  const customerName = readText(retailer, 'name', 'businessName') ?? readText(record, 'shopName', 'retailerName', 'customerName') ?? 'Customer'
  const updatedAt = readText(record, 'updatedAt')

  const shareDispute = async () => {
    const message = `Balance review request for ${customerName}. Current balance shown: ${formatEtb(balance)}. ${disputeReason.trim() || 'Please review this balance with me.'}`
    try {
      if (typeof navigator.share === 'function') await navigator.share({ title: 'Balance review request', text: message })
      else if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(message)
      else window.prompt('Copy this note and send it to the shop:', message)
      setDisputeStatus('Note copied for sharing with the shop.')
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') return
      setDisputeStatus('Could not copy automatically. Please message the shop directly.')
    }
  }

  return (
    <main className="public-statement-shell">
      <header className="public-header"><span className="public-logo"><CircleDollarSign /> DAILY CLOSE</span><span>Secure balance link</span></header>
      <section className="public-statement-card">
        <div className="public-statement-top">
          <span className="public-statement-icon"><CircleDollarSign /></span>
          <p className="eyebrow">CUSTOMER STATEMENT</p>
          <h1>{t('publicStatement', 'en')}</h1>
          <p>For {customerName}</p>
          {updatedAt && <small>Updated {updatedAt}</small>}
        </div>
        <div className="public-balance">
          <span>Current balance due</span>
          <strong>{formatEtb(balance)}</strong>
          {overdue != null && overdue > 0 && <small>Overdue portion: {formatEtb(overdue)}</small>}
          <small>Balance verified from the shop&apos;s server ledger.</small>
        </div>
        <div className="public-confirmation">
          {alreadyConfirmed ? (
            <div className="confirmation-banner">
              <BadgeCheck />
              <span><strong>Balance confirmed / ቀሪው ተረጋግጧል</strong>{readText(record, 'confirmedAt') ? ` · ${formatShortDate(readText(record, 'confirmedAt') ?? '')}` : ''}</span>
            </div>
          ) : (
            <>
              <p>{t('statementDispute', 'en')}</p>
              <Button className="public-confirm-button" onClick={() => confirm.mutate()} disabled={confirm.isPending || balance == null}>
                {confirm.isPending ? 'Confirming…' : t('confirmBalance', 'en')}
              </Button>
              {confirm.isError && <p className="form-error" role="alert">{confirm.error.message}</p>}
            </>
          )}
        </div>
        {transactions.length > 0 && (
          <section className="public-transactions">
            <h2>Recent activity</h2>
            {transactions.map((item, index) => {
              const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
              const valueSantim = readNumber(row, 'amountSantim', 'amount_santim')
              const amount = valueSantim != null ? valueSantim / 100 : readNumber(row, 'amountEtb', 'amount')
              return (
                <div className="public-transaction" key={readText(row, 'id', 'invoiceId') ?? String(index)}>
                  <span>
                    <strong>{readText(row, 'description', 'type', 'reference') ?? 'Ledger entry'}</strong>
                    <small>{formatShortDate(readText(row, 'createdAt', 'date') ?? '')}</small>
                  </span>
                  <strong>{formatEtb(amount)}</strong>
                </div>
              )
            })}
          </section>
        )}
        {transactions.length === 0 && <EmptyState title="Summary statement only" description="Only your current owed and overdue balance are exposed on this public link." />}
        <section className="public-dispute">
          <div className="public-dispute-heading">
            <Clock3 />
            <div>
              <strong>Need to dispute this balance?</strong>
              <p>Submit a discrepancy report directly to the shop&apos;s server or share via WhatsApp.</p>
            </div>
          </div>
          <label className="form-field">
            <span>Reason</span>
            <select value={reasonCode} onChange={(event) => setReasonCode(event.target.value as (typeof DISPUTE_REASONS)[number]['code'])}>
              {DISPUTE_REASONS.map((reason) => (
                <option key={reason.code} value={reason.code}>{reason.label}</option>
              ))}
            </select>
          </label>
          <label className="form-field">
            <span>What looks incorrect?</span>
            <textarea rows={3} value={disputeReason} onChange={(event) => setDisputeReason(event.target.value)} placeholder="Describe the missing payment or returned items" />
          </label>
          <div className="modal-actions">
            <Button variant="outline" type="button" onClick={() => void shareDispute()}>
              <MessageCircle data-icon="inline-start" />Share note
            </Button>
            <Button type="button" onClick={() => submitDispute.mutate()} disabled={submitDispute.isPending}>
              {submitDispute.isPending ? 'Submitting…' : 'Submit dispute'}
            </Button>
          </div>
          {submitDispute.isError && <p className="form-error" role="alert">{submitDispute.error.message}</p>}
          {disputeStatus && <p className="dispute-status" role="status">{disputeStatus}</p>}
        </section>
        <footer>Shared securely for {customerName}. This link is private.</footer>
      </section>
    </main>
  )
}

function PublicError({ title, description }: { title: string; description: string }) {
  return (
    <main className="public-statement-shell">
      <header className="public-header"><span className="public-logo"><CircleDollarSign /> DAILY CLOSE</span><span>Secure balance link</span></header>
      <section className="public-statement-card public-error-card">
        <span className="public-statement-icon"><Clock3 /></span>
        <h1>{title}</h1>
        <p>{description}</p>
      </section>
    </main>
  )
}
