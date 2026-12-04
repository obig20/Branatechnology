'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, ReceiptText, TrendingDown } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, Modal, PageIntro, Panel, StatusChip, useOnline } from '@/components/shared'
import { ApiError, apiRequest, asArray, asRecord, formatEtb, formatShortDate, readNumber, readText } from '@/lib/api'
import { enqueueOperation } from '@/lib/offline/database'
import { formatEthiopian } from '@/calendar'
import { t, type Language } from '@/lib/i18n'

const expenseSchema = z.object({ category: z.string().min(1), amount: z.number().positive(), description: z.string().min(2) })
type ExpenseValues = z.infer<typeof expenseSchema>

function addDays(isoDate: string, delta: number) {
  const [y, m, d] = isoDate.split('-').map(Number)
  return new Date(Date.UTC(y, (m || 1) - 1, (d || 1) + delta)).toISOString().slice(0, 10)
}

export function ExpensesView({ language, isCashier }: { language: Language; isCashier: boolean }) {
  const queryClient = useQueryClient()
  const online = useOnline()
  const todayIso = useMemo(() => new Date().toISOString().slice(0, 10), [])
  const [selectedDate, setSelectedDate] = useState(todayIso)
  const [open, setOpen] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  const ethDate = useMemo(() => {
    const [y, m, d] = selectedDate.split('-').map(Number)
    return formatEthiopian(new Date(y, (m || 1) - 1, d || 1, 12, 0, 0), language)
  }, [language, selectedDate])

  const expensesQuery = useQuery({
    queryKey: ['expenses-today', selectedDate],
    queryFn: () => apiRequest(`/api/v1/expenses?date_str=${encodeURIComponent(selectedDate)}`),
    retry: false,
  })
  const rows = asArray(expensesQuery.data, 'expenses', 'items', 'records')
  const todayTotal = useMemo(() => {
    const serverTotal = readNumber(asRecord(expensesQuery.data), 'totalExpensesEtb')
    if (serverTotal != null) return serverTotal
    return rows.reduce<number>((sum, item) => {
      const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
      const santim = readNumber(row, 'amountSantim', 'amount_santim')
      return sum + (santim != null ? santim / 100 : readNumber(row, 'amountEtb', 'amount') ?? 0)
    }, 0)
  }, [expensesQuery.data, rows])
  const availableCashierCap = Math.max(0, 1000 - todayTotal)

  const createExpense = useMutation({
    mutationFn: async (values: ExpenseValues) => {
      const idempotencyKey = `expense-${crypto.randomUUID()}`
      const payload = {
        idempotencyKey,
        category: values.category,
        amount: values.amount,
        note: values.description.trim(),
        expenseDate: selectedDate,
      }
      try {
        return { status: 'confirmed' as const, result: await apiRequest('/api/v1/expenses', { method: 'POST', body: JSON.stringify(payload) }) }
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 0) && online) throw error
        await enqueueOperation({ kind: 'expense', idempotencyKey, payload })
        return { status: 'pending' as const, result: null }
      }
    },
    onSuccess: async (response) => {
      await queryClient.invalidateQueries({ queryKey: ['expenses-today'] })
      await queryClient.invalidateQueries({ queryKey: ['daily-close-preview'] })
      await queryClient.invalidateQueries({ queryKey: ['offline-outbox'] })
      setOpen(false)
      setMessage(response.status === 'confirmed' ? 'Expense confirmed by the server.' : 'Expense saved offline. It has not been added to the server ledger yet.')
    },
  })

  if (expensesQuery.isPending) return <LoadingState label="Loading expense ledger…" />
  if (expensesQuery.isError) return <><PageIntro title={t('expenses', language)} /><ErrorState error={expensesQuery.error} onRetry={() => void expensesQuery.refetch()} /></>

  return (
    <div className="view-stack">
      <PageIntro
        title={t('expenses', language)}
        description={`${selectedDate} · ${ethDate} — Capture cash leaving the shop and keep a clear record.`}
        action={
          <div className="row-actions">
            <div className="date-stepper" aria-label="Expense date selector">
              <button type="button" className="date-step-btn" onClick={() => setSelectedDate(addDays(selectedDate, -1))} aria-label="Previous day"><ChevronLeft className="size-4" /></button>
              <input type="date" value={selectedDate} max={todayIso} onChange={(e) => { if (e.target.value) setSelectedDate(e.target.value) }} />
              <button type="button" className="date-step-btn" disabled={selectedDate >= todayIso} onClick={() => setSelectedDate(addDays(selectedDate, 1))} aria-label="Next day"><ChevronRight className="size-4" /></button>
            </div>
            <Button onClick={() => setOpen(true)}><ReceiptText data-icon="inline-start" />{t('saveExpense', language)}</Button>
          </div>
        }
      />
      {message && <div className="inline-alert" role="status">{message}<button onClick={() => setMessage(null)} aria-label="Dismiss message">×</button></div>}
      <div className="expense-summary-grid">
        <Panel className="expense-total"><span className="metric-icon metric-rose"><TrendingDown /></span><span><small>Recorded ({selectedDate})</small><strong>{formatEtb(todayTotal, language)}</strong></span></Panel>
        {isCashier && <Panel className="cashier-cap"><span><small>Cashier cash-expense limit</small><strong>{formatEtb(availableCashierCap, language)} remaining</strong></span><StatusChip tone={availableCashierCap > 0 ? 'warning' : 'danger'}>ETB 1,000 / day</StatusChip></Panel>}
      </div>
      <Panel className="table-panel">
        {rows.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>{t('description', language)}</th><th>{t('categoryLabel', language)}</th><th>{t('date', language)}</th><th>Reference</th><th className="align-right">{t('amount', language)}</th></tr></thead>
              <tbody>
                {rows.map((item, index) => {
                  const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                  const santim = readNumber(row, 'amountSantim', 'amount_santim')
                  const amount = santim != null ? santim / 100 : readNumber(row, 'amountEtb', 'amount')
                  return <tr key={readText(row, 'id', 'expenseId') ?? String(index)}><td className="table-primary">{readText(row, 'note', 'description') ?? '—'}</td><td>{readText(row, 'category') ?? '—'}</td><td>{formatShortDate(readText(row, 'recordedAt', 'createdAt', 'shiftDate', 'date') ?? '', language)}</td><td>{readText(row, 'reference', 'userName', 'createdByName') ?? '—'}</td><td className="align-right table-primary">{formatEtb(amount, language)}</td></tr>
                })}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title={t('noExpenses', language)} description="Expenses are loaded directly from the server ledger." />}
      </Panel>
      {open && <ExpenseModal language={language} isCashier={isCashier} online={online} remainingCap={availableCashierCap} isSaving={createExpense.isPending} error={createExpense.error} onClose={() => setOpen(false)} onSave={(values) => createExpense.mutate(values)} />}
    </div>
  )
}

function ExpenseModal({ language, isCashier, online, remainingCap, isSaving, error, onClose, onSave }: {
  language: Language; isCashier: boolean; online: boolean; remainingCap: number; isSaving: boolean; error: unknown; onClose: () => void; onSave: (values: ExpenseValues) => void
}) {
  const form = useForm<ExpenseValues>({ resolver: zodResolver(expenseSchema), defaultValues: { category: '', amount: 0, description: '' } })
  return (
    <Modal title={t('saveExpense', language)} onClose={onClose}>
      <form
        className="form-stack"
        onSubmit={form.handleSubmit((values) => {
          if (isCashier && values.amount > remainingCap) {
            form.setError('amount', { message: `Cashier expense limit remaining today is ${formatEtb(remainingCap, language)}.` })
            return
          }
          onSave(values)
        })}
      >
        <label className="form-field"><span>{t('categoryLabel', language)}</span><select {...form.register('category')}><option value="">Choose category</option><option value="supplies">Shop supplies</option><option value="transport">Transport</option><option value="utilities">Utilities</option><option value="rent">Rent</option><option value="other">Other</option></select>{form.formState.errors.category && <small>Choose a category.</small>}</label>
        <label className="form-field"><span>{t('amount', language)}</span><input type="number" min="0.01" max={isCashier ? remainingCap : undefined} step="0.01" {...form.register('amount', { valueAsNumber: true })} />{form.formState.errors.amount && <small>{form.formState.errors.amount.message}</small>}</label>
        <label className="form-field"><span>{t('description', language)}</span><textarea rows={3} {...form.register('description')} placeholder="What was this expense for?" />{form.formState.errors.description && <small>Enter a short description.</small>}</label>
        {!online && <p className="form-hint">This expense will remain pending on this device until the server confirms it.</p>}
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}>{isSaving ? 'Saving…' : t('saveExpense', language)}</Button></div>
      </form>
    </Modal>
  )
}
