'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, ClipboardCheck, RefreshCw } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, Modal, PageIntro, Panel, StatusChip } from '@/components/shared'
import { apiRequest, asArray, asRecord, formatEtb, readNumber, readText } from '@/lib/api'
import { formatEthiopian } from '@/calendar'
import { t, type Language } from '@/lib/i18n'

const closeSchema = z.object({ countedCash: z.number().nonnegative(), notes: z.string().optional() })
type CloseValues = z.infer<typeof closeSchema>

function addDays(isoDate: string, delta: number) {
  const [y, m, d] = isoDate.split('-').map(Number)
  return new Date(Date.UTC(y, (m || 1) - 1, (d || 1) + delta)).toISOString().slice(0, 10)
}

function loadFloatForDate(isoDate: string): number {
  if (typeof window === 'undefined') return 0
  const saved = window.localStorage.getItem(`dailyclose-opening-${isoDate}`)
  if (saved != null && Number.isFinite(Number(saved))) return Math.max(0, Number(saved))
  const prevClosing = window.localStorage.getItem(`dailyclose-closing-${addDays(isoDate, -1)}`)
  if (prevClosing != null && Number.isFinite(Number(prevClosing))) return Math.max(0, Number(prevClosing))
  return 0
}

function santimOrEtb(record: Record<string, unknown>, santimKeys: string[], etbKeys: string[]) {
  const santim = readNumber(record, ...santimKeys)
  return santim != null ? santim / 100 : readNumber(record, ...etbKeys)
}

export function DailyCloseView({ language }: { language: Language }) {
  const queryClient = useQueryClient()
  const todayIso = useMemo(() => new Date().toISOString().slice(0, 10), [])
  const [selectedDate, setSelectedDate] = useState(todayIso)
  const [openingFloat, setOpeningFloat] = useState(() => loadFloatForDate(todayIso))
  const [confirming, setConfirming] = useState(false)
  const [confirmed, setConfirmed] = useState<Record<string, unknown> | null>(null)

  useEffect(() => {
    setOpeningFloat(loadFloatForDate(selectedDate))
    setConfirmed(null)
  }, [selectedDate])

  const preview = useQuery({
    queryKey: ['daily-close-preview', selectedDate],
    queryFn: () => apiRequest(`/api/v1/daily-close/preview?shift_date=${encodeURIComponent(selectedDate)}`),
    retry: false,
  })
  const briefing = useQuery({
    queryKey: ['daily-close-briefing', selectedDate],
    queryFn: () => apiRequest(`/api/v1/daily-close/briefing?shift_date=${encodeURIComponent(selectedDate)}`),
    retry: false,
  })
  const form = useForm<CloseValues>({ resolver: zodResolver(closeSchema), defaultValues: { countedCash: 0, notes: '' } })

  const record = asRecord(preview.data)
  const breakdown = asRecord(record.cashBreakdown ?? record.breakdown ?? record)
  const shiftDate = readText(record, 'shiftDate') ?? selectedDate
  const isAlreadyClosed = Boolean(record.isAlreadyClosed)
  const expectedCash = santimOrEtb(breakdown, ['expectedCashSantim', 'cashExpectedSantim'], ['expectedCashEtb', 'cashExpectedEtb', 'expectedCash'])
  const cashInflows = santimOrEtb(breakdown, ['cashInflowsSantim'], ['cashInflowsEtb', 'cashSalesEtb', 'cashSales'])
  const cashRepayments = santimOrEtb(breakdown, ['creditRepaidSantim'], ['creditRepaidEtb', 'cashRepaymentsEtb'])
  const cashExpenses = santimOrEtb(breakdown, ['totalExpensesSantim'], ['totalExpensesEtb', 'cashExpensesEtb'])
  const effectiveExpected = expectedCash ?? ((cashInflows ?? 0) - (cashExpenses ?? 0))
  const physicalDrawerExpected = effectiveExpected == null ? null : effectiveExpected + openingFloat
  const countedCash = form.watch('countedCash')
  const difference = physicalDrawerExpected == null ? null : Number(countedCash || 0) - physicalDrawerExpected

  const ethDateFallback = useMemo(() => {
    const [y, m, d] = shiftDate.split('-').map(Number)
    return formatEthiopian(new Date(y, (m || 1) - 1, d || 1, 12, 0, 0), language)
  }, [language, shiftDate])

  const briefRecord = asRecord(briefing.data)
  const whatHappened = asRecord(briefRecord.whatHappened)
  const whyItHappened = asRecord(briefRecord.whyItHappened)
  const whatToDoTomorrow = asRecord(briefRecord.whatToDoTomorrow)
  const prioritizedActions = asArray(whatToDoTomorrow, 'prioritizedActions')
  const ethDateBilingual = readText(briefRecord, 'ethiopianDateBilingual', 'ethiopianDate') ?? ethDateFallback

  const handleOpeningChange = (nextVal: number) => {
    const clean = Number.isFinite(nextVal) && nextVal >= 0 ? Math.round(nextVal * 100) / 100 : 0
    setOpeningFloat(clean)
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(`dailyclose-opening-${selectedDate}`, String(clean))
    }
  }

  const submitClose = useMutation({
    mutationFn: (values: CloseValues) => {
      const physicalCounted = Number(values.countedCash || 0)
      const netCashCounted = Math.max(0, Math.round((physicalCounted - openingFloat) * 100) / 100)
      const floatMeta = openingFloat > 0 ? `[Opening cash float: ${openingFloat.toFixed(2)} ETB; Physical drawer counted: ${physicalCounted.toFixed(2)} ETB]` : ''
      const noteText = [values.notes?.trim() ?? '', floatMeta].filter(Boolean).join(' · ')
      return apiRequest('/api/v1/daily-close/submit', {
        method: 'POST',
        body: JSON.stringify({
          idempotencyKey: `close-${crypto.randomUUID()}`,
          shiftDate,
          countedCashEtb: openingFloat > 0 ? netCashCounted : physicalCounted,
          ...(noteText ? { varianceReasonNote: noteText } : {}),
          allowReopen: isAlreadyClosed,
        }),
      })
    },
    onSuccess: async (result, variables) => {
      if (typeof window !== 'undefined') {
        window.localStorage.setItem(`dailyclose-closing-${shiftDate}`, String(variables.countedCash))
      }
      setConfirmed(asRecord(result))
      setConfirming(false)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['daily-close-preview'] }),
        queryClient.invalidateQueries({ queryKey: ['daily-close-briefing'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-today'] }),
      ])
    },
  })

  if (preview.isPending || briefing.isPending) return <LoadingState label="Preparing your end-of-day reconciliation…" />
  if (preview.isError) return <><PageIntro title={t('dailyClose', language)} /><ErrorState error={preview.error} onRetry={() => void preview.refetch()} /></>

  const narratives = [
    readText(whyItHappened, 'cashVarianceNarrative'),
    readText(whyItHappened, 'tenderMixNarrative'),
    readText(whyItHappened, 'creditExpansionNarrative'),
    readText(whyItHappened, 'grossMarginNarrative'),
    readText(whyItHappened, 'expenseInsightNarrative'),
  ].filter((value): value is string => Boolean(value))

  return (
    <div className="view-stack">
      <PageIntro
        title={t('dailyClose', language)}
        description={`${shiftDate} · ${ethDateBilingual}`}
        action={
          <div className="row-actions">
            <div className="date-stepper" aria-label="Daily close shift date">
              <button type="button" className="date-step-btn" onClick={() => setSelectedDate(addDays(selectedDate, -1))} aria-label="Previous day"><ChevronLeft className="size-4" /></button>
              <input type="date" value={selectedDate} max={todayIso} onChange={(e) => { if (e.target.value) setSelectedDate(e.target.value) }} />
              <button type="button" className="date-step-btn" disabled={selectedDate >= todayIso} onClick={() => setSelectedDate(addDays(selectedDate, 1))} aria-label="Next day"><ChevronRight className="size-4" /></button>
            </div>
            <Button variant="outline" size="sm" onClick={() => { void preview.refetch(); void briefing.refetch() }}><RefreshCw data-icon="inline-start" />Refresh</Button>
          </div>
        }
      />
      {confirmed && <div className="confirmation-banner" role="status"><CheckCircle2 /><span><strong>Daily close submitted.</strong> {readText(confirmed, 'closeoutId', 'reference', 'closeId', 'id') ?? 'The server accepted the close.'}</span></div>}
      {isAlreadyClosed && !confirmed && <div className="inline-alert" role="status">Shift {shiftDate} was already closed. Submitting again will re-open and record the updated count (Owner only).</div>}
      {briefing.isError && <div className="inline-alert" role="status">Briefing unavailable: {briefing.error.message}</div>}

      <Panel className="briefing-panel">
        <div className="panel-heading"><div><p className="eyebrow">TODAY AT A GLANCE</p><h2>{t('briefing', language)}</h2></div><StatusChip tone="good">Live ledger</StatusChip></div>
        {narratives.length || prioritizedActions.length ? (
          <div className="view-stack" style={{ gap: 10 }}>
            {readNumber(whatHappened, 'grossSalesEtb') != null && (
              <div className="repayment-balance">
                <span>Gross sales: <strong>{formatEtb(readNumber(whatHappened, 'grossSalesEtb'), language)}</strong></span>
                <span>Net cash flow: <strong>{formatEtb(readNumber(whatHappened, 'netCashFlowEtb'), language)}</strong></span>
                <span>Margin: <strong>{readNumber(whatHappened, 'grossMarginPct') ?? 0}%</strong></span>
              </div>
            )}
            {narratives.length > 0 && <ul className="briefing-list">{narratives.map((line, index) => <li key={index}>{line}</li>)}</ul>}
            {prioritizedActions.length > 0 && (
              <ul className="briefing-list">
                {prioritizedActions.slice(0, 4).map((item, index) => {
                  const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                  return <li key={index}><strong>{readText(row, 'title') ?? 'Action'}:</strong> {readText(row, 'description') ?? ''}</li>
                })}
              </ul>
            )}
          </div>
        ) : <EmptyState title="No briefing provided" description="Daily highlights will appear when transactions are recorded." />}
      </Panel>

      <div className="close-layout">
        <Panel>
          <div className="panel-heading"><div><p className="eyebrow">CASH RECONCILIATION</p><h2>Drawer count</h2></div><span className="metric-icon metric-blue"><ClipboardCheck /></span></div>
          <label className="form-field" style={{ marginBottom: 12 }}>
            <span>{t('openingCash', language)} (ETB · carried from previous drawer)</span>
            <input type="number" min="0" step="0.01" value={openingFloat} onChange={(e) => handleOpeningChange(Number(e.target.value))} />
          </label>
          <div className="reconciliation-lines">
            {openingFloat > 0 && <div><span>Opening cash float</span><strong>{formatEtb(openingFloat, language)}</strong></div>}
            <div><span>+ Cash inflows</span><strong>{formatEtb(cashInflows, language)}</strong></div>
            <div><span>Credit repaid ({shiftDate})</span><strong>{formatEtb(cashRepayments, language)}</strong></div>
            <div><span>− Cash expenses</span><strong className="negative-amount">− {formatEtb(cashExpenses, language)}</strong></div>
            <div><span>{t('expectedCash', language)} (shift net)</span><strong>{formatEtb(effectiveExpected, language)}</strong></div>
            {openingFloat > 0 && <div className="reconciliation-total"><span>Expected physical drawer total</span><strong>{formatEtb(physicalDrawerExpected, language)}</strong></div>}
          </div>
          <form className="form-stack close-count-form" onSubmit={form.handleSubmit(() => setConfirming(true))}>
            <label className="form-field"><span>{openingFloat > 0 ? 'Physical drawer counted total (ETB)' : `${t('countedCash', language)} (ETB)`}</span><input type="number" min="0" step="0.01" {...form.register('countedCash', { valueAsNumber: true })} />{form.formState.errors.countedCash && <small>Enter a valid counted amount.</small>}</label>
            <label className="form-field"><span>Variance reason / notes (optional)</span><textarea rows={3} {...form.register('notes')} placeholder="Explain any cash difference." /></label>
            {difference != null && <div className={`difference-line${Math.abs(difference) > 0.01 ? ' difference-alert' : ''}`}><span>{t('difference', language)}</span><strong>{formatEtb(difference, language)}</strong>{Math.abs(difference) > 0.01 && <AlertTriangle aria-hidden="true" />}</div>}
            {effectiveExpected == null && <p className="form-hint">Expected cash is unavailable from the preview. Confirm the figures before submitting.</p>}
            {submitClose.isError && <p className="form-error" role="alert">{submitClose.error.message}</p>}
            <Button type="submit" size="lg" disabled={effectiveExpected == null}>{t('submitClose', language)}</Button>
          </form>
        </Panel>
        <Panel className="close-side-panel">
          <p className="eyebrow">PAYMENT CHANNELS</p>
          <h2>End-of-day totals</h2>
          <div className="channel-total"><span>Telebirr</span><strong>{formatEtb(santimOrEtb(breakdown, ['expectedTelebirrSantim'], ['expectedTelebirrEtb', 'telebirrEtb']), language)}</strong></div>
          <div className="channel-total"><span>CBE Birr</span><strong>{formatEtb(santimOrEtb(breakdown, ['expectedCbeSantim'], ['expectedCbeEtb', 'cbeBirrEtb']), language)}</strong></div>
          <div className="channel-total"><span>Bank of Abyssinia (BOA)</span><strong>{formatEtb(santimOrEtb(breakdown, ['expectedBoaSantim'], ['expectedBoaEtb', 'boaEtb']) ?? 0, language)}</strong></div>
          <div className="channel-total"><span>Credit issued</span><strong>{formatEtb(santimOrEtb(breakdown, ['creditIssuedSantim'], ['creditIssuedEtb', 'creditEtb']), language)}</strong></div>
          <div className="channel-total"><span>L2 Verified / Unverified</span><strong>{readNumber(record, 'digitalL2VerifiedCount') ?? 0} / {readNumber(record, 'digitalUnverifiedCount') ?? 0}</strong></div>
          <div className="close-note"><AlertTriangle /><p>Only submit after counting the physical drawer. The server record carries an idempotency key.</p></div>
        </Panel>
      </div>

      {confirming && (
        <Modal title={t('confirmClose', language)} onClose={() => setConfirming(false)}>
          <div className="confirmation-copy">
            <p>Please review your final count. This will submit a permanent daily-close record for {shiftDate}.</p>
            {openingFloat > 0 && <div><span>Opening cash float</span><strong>{formatEtb(openingFloat, language)}</strong></div>}
            <div><span>Expected {openingFloat > 0 ? 'physical drawer' : 'cash'}</span><strong>{formatEtb(physicalDrawerExpected, language)}</strong></div>
            <div><span>Counted</span><strong>{formatEtb(Number(countedCash || 0), language)}</strong></div>
            <div><span>Difference</span><strong>{formatEtb(difference, language)}</strong></div>
          </div>
          {submitClose.isError && <p className="form-error" role="alert">{submitClose.error.message}</p>}
          <div className="modal-actions"><Button variant="outline" onClick={() => setConfirming(false)}>{t('cancel', language)}</Button><Button onClick={form.handleSubmit((values) => submitClose.mutate(values))} disabled={submitClose.isPending}>{submitClose.isPending ? 'Submitting…' : t('confirmClose', language)}</Button></div>
        </Modal>
      )}
    </div>
  )
}
