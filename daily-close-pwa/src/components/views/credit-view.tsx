'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownLeft, ArrowUpRight, Camera, MessageCircle, Plus, Search, SlidersHorizontal, Truck, Wallet } from 'lucide-react'
import { useCallback, useMemo, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, Modal, PageIntro, Panel, ScannerPanel, StatusChip, useOnline } from '@/components/shared'
import { ApiError, apiRequest, asArray, asRecord, formatEtb, readNumber, readText } from '@/lib/api'
import { checkLocalDuplicateReference, enqueueOperation, recordUsedDigitalReferences, updateOutbox, type PendingReceiptVerification } from '@/lib/offline/database'
import { parseDigitalReceipt } from '@/lib/offline/receipt-parser'
import { normalizeEthiopianPhone } from '@/printer'
import { t, type Language } from '@/lib/i18n'

const customerSchema = z.object({ name: z.string().min(2), phone: z.string().min(6), creditLimit: z.number().positive() })
const supplierSchema = z.object({ name: z.string().min(2), phone: z.string().optional(), tinNumber: z.string().optional(), leadTimeDays: z.number().int().min(1).max(365), paymentTermsDays: z.number().int().min(0).max(365) })
const repaymentSchema = z.object({ amount: z.number().positive(), method: z.enum(['cash', 'telebirr', 'cbe_birr', 'boa']), reference: z.string().optional() })
const creditLimitSchema = z.object({ creditLimit: z.number().nonnegative() })

type CustomerValues = z.infer<typeof customerSchema>
type SupplierValues = z.infer<typeof supplierSchema>
type RepaymentValues = z.infer<typeof repaymentSchema>
type CreditLimitValues = z.infer<typeof creditLimitSchema>
type RepaymentReceiptData = { customerName: string; customerPhone?: string; amount: number; method: RepaymentValues['method']; reference: string | null; requestId: string; status: 'confirmed' | 'pending' }

const SAMPLE_SMS_TELEBIRR = 'You have received ETB 1,250.00 from Abebe Bikila (0911223344) on 29/11/2026. Transaction ID: BKL78945612.'
const SAMPLE_SMS_CBE = 'Dear Customer, Your account 1000123456789 has been Credited with ETB 2,400.00 Ref: FT26333ABCD9.'

export function CreditView({ language, shopName = 'Daily Close', canManageCredit = false, canSeeSuppliers = false }: {
  language: Language; shopName?: string; canManageCredit?: boolean; canSeeSuppliers?: boolean
}) {
  const queryClient = useQueryClient()
  const online = useOnline()
  const [duesTab, setDuesTab] = useState<'collect' | 'pay'>('collect')
  const [search, setSearch] = useState('')
  const [addOpen, setAddOpen] = useState(false)
  const [addSupplierOpen, setAddSupplierOpen] = useState(false)
  const [limitCustomer, setLimitCustomer] = useState<Record<string, unknown> | null>(null)
  const [repaymentCustomer, setRepaymentCustomer] = useState<Record<string, unknown> | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [repaymentReceipt, setRepaymentReceipt] = useState<RepaymentReceiptData | null>(null)

  const customersQuery = useQuery({ queryKey: ['retailers'], queryFn: () => apiRequest('/api/v1/shops/overdue'), retry: false })
  const suppliersQuery = useQuery({ queryKey: ['inventory-suppliers'], queryFn: () => apiRequest('/api/v1/inventory/suppliers'), enabled: canSeeSuppliers, retry: false })
  const customers = asArray(customersQuery.data, 'retailers', 'customers', 'items')
  const suppliers = asArray(suppliersQuery.data, 'suppliers')

  const filtered = useMemo(() => customers.filter((item) => {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
    const term = search.trim().toLowerCase()
    return !term || [readText(row, 'name'), readText(row, 'businessName'), readText(row, 'phone')].some((value) => value?.toLowerCase().includes(term))
  }), [customers, search])

  const filteredSuppliers = useMemo(() => suppliers.filter((item) => {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
    const term = search.trim().toLowerCase()
    return !term || [readText(row, 'name'), readText(row, 'phone'), readText(row, 'tin_number')].some((value) => value?.toLowerCase().includes(term))
  }), [suppliers, search])

  const invalidateCredit = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['retailers'] }),
      queryClient.invalidateQueries({ queryKey: ['inventory-suppliers'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard-today'] }),
      queryClient.invalidateQueries({ queryKey: ['pos-catalog'] }),
      queryClient.invalidateQueries({ queryKey: ['offline-outbox'] }),
    ])
  }

  const addSupplier = useMutation({
    mutationFn: (values: SupplierValues) => apiRequest('/api/v1/inventory/suppliers', {
      method: 'POST',
      body: JSON.stringify({
        name: values.name.trim(),
        ...(values.phone?.trim() ? { phone: values.phone.trim() } : {}),
        ...(values.tinNumber?.trim() ? { tin_number: values.tinNumber.trim() } : {}),
        lead_time_days: values.leadTimeDays,
        payment_terms_days: values.paymentTermsDays,
      }),
    }),
    onSuccess: async () => {
      await invalidateCredit()
      setAddSupplierOpen(false)
      setNotice('Supplier saved cleanly.')
    },
  })

  const addCustomer = useMutation({
    mutationFn: (values: CustomerValues) => apiRequest('/api/v1/retailers', {
      method: 'POST',
      body: JSON.stringify({ name: values.name.trim(), phone: values.phone.trim(), creditLimitEtb: values.creditLimit }),
    }),
    onSuccess: async () => {
      await invalidateCredit()
      setAddOpen(false)
      setNotice('Customer saved by the server.')
    },
  })

  const updateLimit = useMutation({
    mutationFn: (values: { customerId: string; creditLimitEtb: number }) => apiRequest(`/api/v1/retailers/${encodeURIComponent(values.customerId)}/credit-limit`, {
      method: 'PATCH',
      body: JSON.stringify({ creditLimitEtb: values.creditLimitEtb }),
    }),
    onSuccess: async () => {
      await invalidateCredit()
      setLimitCustomer(null)
      setNotice('Credit limit updated by the server.')
    },
  })

  const repayment = useMutation({
    mutationFn: async (variables: { customerId: string; customerName: string; customerPhone?: string; values: RepaymentValues; idempotencyKey: string }) => {
      const isDigital = variables.values.method !== 'cash'
      const rawRef = variables.values.reference?.trim() ?? ''
      const parsed = isDigital && rawRef ? parseDigitalReceipt(rawRef, variables.values.method as 'telebirr' | 'cbe_birr' | 'boa') : null
      const canonicalRef = parsed?.reference ?? rawRef

      if (isDigital && canonicalRef) {
        const dup = await checkLocalDuplicateReference(canonicalRef)
        if (dup) {
          throw new ApiError(`Duplicate receipt reference '${dup.reference}' already used on this device — DO NOT RELEASE GOODS.`, 409)
        }
      }

      const payload = {
        idempotencyKey: variables.idempotencyKey,
        shopId: variables.customerId,
        amount: variables.values.amount,
        paymentMethod: variables.values.method,
        ...(canonicalRef ? { reference: canonicalRef } : {}),
      }
      const offlinePayload = {
        ...payload,
        ...(isDigital ? { pendingVerification: true } : {}),
      }
      const pendingVerifications: PendingReceiptVerification[] = isDigital && canonicalRef
        ? [{
            paymentMethod: variables.values.method,
            reference: canonicalRef,
            rawText: rawRef || canonicalRef,
            expectedAmountEtb: variables.values.amount,
            status: online ? 'verified' : 'pending_verification',
          }]
        : []

      try {
        const result = await apiRequest('/api/v1/credits/repayments', { method: 'POST', body: JSON.stringify(payload) })
        if (pendingVerifications.length) {
          const lineId = readText(asRecord(result), 'paymentLineId', 'repaymentId') ?? undefined
          await recordUsedDigitalReferences(
            pendingVerifications.map((pv) => ({
              reference: pv.reference,
              provider: pv.paymentMethod,
              amountSantim: Math.round(pv.expectedAmountEtb * 100),
              operationId: variables.idempotencyKey,
              status: 'verified',
              paymentLineId: lineId,
            })),
          )
        }
        return {
          status: 'confirmed' as const,
          result,
          payload,
        }
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 0) && online) throw error
        const saved = await enqueueOperation({
          kind: 'repayment',
          idempotencyKey: variables.idempotencyKey,
          payload: offlinePayload,
          ...(pendingVerifications.length ? { pendingVerifications } : {}),
        })
        if (pendingVerifications.length) {
          await updateOutbox({ ...saved, status: 'pending', pendingVerifications })
          await recordUsedDigitalReferences(
            pendingVerifications.map((pv) => ({
              reference: pv.reference,
              provider: pv.paymentMethod,
              amountSantim: Math.round(pv.expectedAmountEtb * 100),
              operationId: saved.id,
              status: 'pending_verification',
            })),
          )
        }
        return { status: 'pending' as const, result: null, payload }
      }
    },
    onSuccess: async ({ status, result }, variables) => {
      await invalidateCredit()
      const record = asRecord(result)
      const amountSantim = readNumber(record, 'amountSantim', 'amount_santim', 'amountPaidSantim')
      setRepaymentReceipt({
        customerName: variables.customerName,
        customerPhone: variables.customerPhone,
        amount: readNumber(record, 'amountEtb', 'amount', 'amountPaidEtb') ?? (amountSantim != null ? amountSantim / 100 : variables.values.amount),
        method: variables.values.method,
        reference: readText(record, 'reference', 'repaymentReference', 'repaymentId', 'id'),
        requestId: variables.idempotencyKey,
        status,
      })
      setRepaymentCustomer(null)
      setNotice(status === 'confirmed' ? 'Repayment recorded by the server.' : 'Repayment saved offline and is awaiting server confirmation.')
    },
  })

  const createShareLink = useMutation({
    mutationFn: async (customerId: string) => apiRequest(`/api/v1/retailers/${encodeURIComponent(customerId)}/share-link`),
    onSuccess: (result, customerId) => {
      const record = asRecord(result)
      const url = readText(record, 'shareUrl', 'url', 'link')
      if (!url) { setNotice('The service did not return a statement URL.'); return }
      const customer = customers.find((item) => {
        const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
        return readText(row, 'id', 'retailerId') === customerId
      })
      const row = customer && typeof customer === 'object' ? customer as Record<string, unknown> : {}
      const message = `የእርስዎ የሂሳብ መግለጫ / Your shop balance statement: ${url}\nIf anything looks wrong, please contact the shop before confirming.`
      const waPhone = normalizeEthiopianPhone(readText(row, 'phone'))
      window.open(`https://wa.me/${waPhone ?? ''}?text=${encodeURIComponent(message)}`, '_blank', 'noopener,noreferrer')
      setNotice('Secure balance statement opened for WhatsApp sharing.')
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : 'Could not create a statement link.'),
  })

  if (customersQuery.isPending) return <LoadingState label="Loading customer balances…" />
  if (customersQuery.isError) return <><PageIntro title={t('credit', language)} /><ErrorState error={customersQuery.error} onRetry={() => void customersQuery.refetch()} /></>

  const totalDue = customers.reduce<number>((sum, item) => {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
    const santim = readNumber(row, 'outstandingBalanceSantim', 'balanceDueSantim')
    return sum + (santim != null ? santim / 100 : readNumber(row, 'owed', 'outstandingBalanceEtb', 'balanceDueEtb', 'balanceDue') ?? 0)
  }, 0)

  const totalPayable = suppliers.reduce<number>((sum, item) => {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
    const santim = readNumber(row, 'outstanding_payable_santim')
    return sum + (santim != null ? santim / 100 : readNumber(row, 'outstanding_payable_etb') ?? 0)
  }, 0)

  return (
    <div className="view-stack">
      <PageIntro
        title={t('credit', language)}
        description="Track customer defter balances (To Collect) and supplier credit payables (To Pay)."
        action={duesTab === 'pay' && canSeeSuppliers ? (
          <Button onClick={() => setAddSupplierOpen(true)}><Plus data-icon="inline-start" />{t('addSupplier', language)}</Button>
        ) : (
          <Button onClick={() => setAddOpen(true)}><Plus data-icon="inline-start" />{t('addCustomer', language)}</Button>
        )}
      />

      <div className="credit-summary">
        <Panel className="credit-total-card" >
          <span className="summary-icon"><Wallet /></span>
          <span>
            <small>{t('toCollect', language)}</small>
            <strong>{formatEtb(totalDue, language)}</strong>
          </span>
        </Panel>
        {canSeeSuppliers ? (
          <Panel className="credit-total-card">
            <span className="summary-icon"><ArrowUpRight /></span>
            <span>
              <small>{t('toPay', language)}</small>
              <strong>{formatEtb(totalPayable, language)}</strong>
            </span>
          </Panel>
        ) : (
          <Panel className="credit-summary-note">
            <strong>Customer balances stay private</strong>
            <p>Shared statements use HMAC-SHA256 signed URLs returned by your backend.</p>
          </Panel>
        )}
      </div>

      {notice && <div className="inline-alert" role="status">{notice}<button onClick={() => setNotice(null)} aria-label="Dismiss message">×</button></div>}

      <div className="ux-toolbar">
        {canSeeSuppliers && (
          <div className="tab-strip" role="tablist" aria-label="Dues view mode">
            <button type="button" role="tab" aria-selected={duesTab === 'collect'} className={`tab-pill${duesTab === 'collect' ? ' is-active' : ''}`} onClick={() => setDuesTab('collect')}>{t('toCollect', language)} ({customers.length})</button>
            <button type="button" role="tab" aria-selected={duesTab === 'pay'} className={`tab-pill${duesTab === 'pay' ? ' is-active' : ''}`} onClick={() => setDuesTab('pay')}>{t('toPay', language)} ({suppliers.length})</button>
          </div>
        )}
        <label className="search-control"><Search aria-hidden="true" /><input aria-label="Search dues" placeholder="Search by name or phone" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
      </div>

      {duesTab === 'pay' && canSeeSuppliers ? (
        <Panel className="table-panel">
          {suppliersQuery.isPending ? <LoadingState label="Loading supplier payables…" /> : suppliersQuery.isError ? <ErrorState error={suppliersQuery.error} onRetry={() => void suppliersQuery.refetch()} /> : filteredSuppliers.length ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Supplier</th><th>Phone / TIN</th><th>Lead Time</th><th>Terms</th><th className="align-right">To Pay (Payable)</th></tr></thead>
                <tbody>
                  {filteredSuppliers.map((item, idx) => {
                    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                    const payable = readNumber(row, 'outstanding_payable_etb') ?? ((readNumber(row, 'outstanding_payable_santim') ?? 0) / 100)
                    return (
                      <tr key={readText(row, 'id') ?? String(idx)}>
                        <td><div className="customer-cell"><span className="customer-initial"><Truck /></span><span><strong>{readText(row, 'name') ?? '—'}</strong><small>Supplier</small></span></div></td>
                        <td>{readText(row, 'phone') ?? '—'}{readText(row, 'tin_number') ? ` · TIN ${readText(row, 'tin_number')}` : ''}</td>
                        <td>{readNumber(row, 'lead_time_days') ?? 7}d</td>
                        <td>{readNumber(row, 'payment_terms_days') ?? 0}d net</td>
                        <td className="align-right table-primary">{formatEtb(payable, language)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              title="No suppliers added yet"
              description="Add suppliers and select 'On Supplier Credit' when receiving stock in Inventory to track Payables here."
              action={<Button variant="outline" onClick={() => setAddSupplierOpen(true)}>{t('addSupplier', language)}</Button>}
            />
          )}
        </Panel>
      ) : (
        <Panel className="table-panel">
        {filtered.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>{t('customer', language)}</th><th>{t('phone', language)}</th><th>{t('balance', language)}</th><th>{t('limit', language)}</th><th>{t('utilization', language)}</th><th aria-label="Actions" /></tr></thead>
              <tbody>
                {filtered.map((item, index) => {
                  const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                  const balanceSantim = readNumber(row, 'outstandingBalanceSantim', 'balanceDueSantim')
                  const limitSantim = readNumber(row, 'creditLimitSantim', 'credit_limit_santim')
                  const balance = balanceSantim != null ? balanceSantim / 100 : readNumber(row, 'owed', 'outstandingBalanceEtb', 'balanceDueEtb', 'balanceDue')
                  const limit = limitSantim != null ? limitSantim / 100 : readNumber(row, 'creditLimitEtb', 'creditLimit')
                  const overdueDays = readNumber(row, 'overdueDays') ?? 0
                  const utilization = balance != null && limit && limit > 0 ? Math.min(100, Math.round(balance / limit * 100)) : null
                  const id = readText(row, 'id', 'retailerId') ?? ''
                  return (
                    <tr key={id || index}>
                      <td>
                        <div className="customer-cell">
                          <span className="customer-initial">{(readText(row, 'name', 'businessName') ?? 'C').slice(0, 1).toUpperCase()}</span>
                          <span>
                            <strong>{readText(row, 'name', 'businessName') ?? '—'}</strong>
                            <small>{overdueDays > 0 ? `${overdueDays}d overdue` : 'Retail customer'}</small>
                          </span>
                        </div>
                      </td>
                      <td>{readText(row, 'phone') ?? '—'}</td>
                      <td className="table-primary">{formatEtb(balance, language)}</td>
                      <td>{formatEtb(limit, language)}</td>
                      <td>
                        {utilization == null ? '—' : (
                          <div className="utilization">
                            <div className="utilization-track"><span style={{ width: `${utilization}%` }} /></div>
                            <small>{utilization}%</small>
                          </div>
                        )}
                      </td>
                      <td>
                        <div className="row-actions">
                          <Button variant="outline" size="sm" onClick={() => setRepaymentCustomer(row)}><ArrowDownLeft data-icon="inline-start" />{t('recordRepayment', language)}</Button>
                          <Button variant="ghost" size="icon" aria-label={`Share statement for ${readText(row, 'name', 'businessName') ?? 'customer'}`} onClick={() => createShareLink.mutate(id)} disabled={!id || createShareLink.isPending}><MessageCircle /></Button>
                          {canManageCredit && <Button variant="ghost" size="icon" aria-label={`Adjust credit limit for ${readText(row, 'name', 'businessName') ?? 'customer'}`} onClick={() => setLimitCustomer(row)}><SlidersHorizontal /></Button>}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : customers.length ? <EmptyState title={t('noResults', language)} /> : <EmptyState title={t('emptyCustomers', language)} description={t('noCreditHistory', language)} action={<Button variant="outline" onClick={() => setAddOpen(true)}>{t('addCustomer', language)}</Button>} />}
        </Panel>
      )}
      {addOpen && <CustomerModal language={language} isSaving={addCustomer.isPending} error={addCustomer.error} onClose={() => setAddOpen(false)} onSave={(values) => addCustomer.mutate(values)} />}
      {addSupplierOpen && <SupplierModal language={language} isSaving={addSupplier.isPending} error={addSupplier.error} onClose={() => setAddSupplierOpen(false)} onSave={(values) => addSupplier.mutate(values)} />}
      {limitCustomer && <CreditLimitModal customer={limitCustomer} language={language} isSaving={updateLimit.isPending} error={updateLimit.error} onClose={() => setLimitCustomer(null)} onSave={(creditLimitEtb) => { const customerId = readText(limitCustomer, 'id', 'retailerId'); if (customerId) updateLimit.mutate({ customerId, creditLimitEtb }) }} />}
      {repaymentCustomer && (
        <RepaymentModal
          customer={repaymentCustomer}
          language={language}
          isSaving={repayment.isPending}
          error={repayment.error}
          online={online}
          onClose={() => setRepaymentCustomer(null)}
          onSave={(values) => {
            const customerId = readText(repaymentCustomer, 'id', 'retailerId')
            if (!customerId) return
            repayment.mutate({
              customerId,
              customerName: readText(repaymentCustomer ?? {}, 'name', 'businessName') ?? 'Customer',
              customerPhone: readText(repaymentCustomer ?? {}, 'phone') ?? undefined,
              values,
              idempotencyKey: `repay-${crypto.randomUUID()}`,
            })
          }}
        />
      )}
      {repaymentReceipt && <RepaymentReceiptModal receipt={repaymentReceipt} shopName={shopName} language={language} onClose={() => setRepaymentReceipt(null)} />}
    </div>
  )
}

function CustomerModal({ language, isSaving, error, onClose, onSave }: { language: Language; isSaving: boolean; error: unknown; onClose: () => void; onSave: (values: CustomerValues) => void }) {
  const form = useForm<CustomerValues>({ resolver: zodResolver(customerSchema), defaultValues: { name: '', phone: '', creditLimit: 0 } })
  return (
    <Modal title={t('addCustomer', language)} onClose={onClose}>
      <form className="form-stack" onSubmit={form.handleSubmit(onSave)}>
        <label className="form-field"><span>{t('customer', language)}</span><input {...form.register('name')} autoFocus />{form.formState.errors.name && <small>Enter the customer&apos;s name.</small>}</label>
        <label className="form-field"><span>{t('phone', language)}</span><input {...form.register('phone')} inputMode="tel" autoComplete="tel" />{form.formState.errors.phone && <small>Enter a valid phone number.</small>}</label>
        <label className="form-field"><span>{t('limit', language)} (ETB)</span><input type="number" min="0.01" step="0.01" {...form.register('creditLimit', { valueAsNumber: true })} />{form.formState.errors.creditLimit && <small>Enter a positive credit limit.</small>}</label>
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}>{isSaving ? 'Saving…' : t('save', language)}</Button></div>
      </form>
    </Modal>
  )
}

function CreditLimitModal({ customer, language, isSaving, error, onClose, onSave }: { customer: Record<string, unknown>; language: Language; isSaving: boolean; error: unknown; onClose: () => void; onSave: (value: number) => void }) {
  const currentSantim = readNumber(customer, 'creditLimitSantim', 'credit_limit_santim')
  const current = currentSantim != null ? currentSantim / 100 : readNumber(customer, 'creditLimitEtb', 'creditLimit') ?? 0
  const form = useForm<CreditLimitValues>({ resolver: zodResolver(creditLimitSchema), defaultValues: { creditLimit: current } })
  return (
    <Modal title={`Adjust credit limit · ${readText(customer, 'name', 'businessName') ?? ''}`} onClose={onClose}>
      <form className="form-stack" onSubmit={form.handleSubmit(({ creditLimit }) => onSave(creditLimit))}>
        <label className="form-field"><span>{t('limit', language)} (ETB)</span><input type="number" min="0" step="0.01" {...form.register('creditLimit', { valueAsNumber: true })} /><small>Set to zero to stop new credit sales while retaining the account history.</small></label>
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}>{isSaving ? 'Saving…' : t('save', language)}</Button></div>
      </form>
    </Modal>
  )
}

function RepaymentModal({ customer, language, isSaving, error, online, onClose, onSave }: { customer: Record<string, unknown>; language: Language; isSaving: boolean; error: unknown; online: boolean; onClose: () => void; onSave: (values: RepaymentValues) => void }) {
  const [verifiedKey, setVerifiedKey] = useState('')
  const [verificationMessage, setVerificationMessage] = useState('')
  const [localDupMsg, setLocalDupMsg] = useState('')
  const [showScanner, setShowScanner] = useState(false)
  const form = useForm<RepaymentValues>({ resolver: zodResolver(repaymentSchema), defaultValues: { amount: 0, method: 'cash', reference: '' } })
  const amount = form.watch('amount')
  const method = form.watch('method')
  const reference = form.watch('reference') ?? ''
  const verificationKey = `${method}:${amount}:${reference.trim()}`
  const balanceSantim = readNumber(customer, 'outstandingBalanceSantim', 'balanceDueSantim')
  const balance = balanceSantim != null ? balanceSantim / 100 : readNumber(customer, 'owed', 'outstandingBalanceEtb', 'balanceDueEtb', 'balanceDue')

  const checkReferenceLocally = useCallback(async (val: string, activeMethod: RepaymentValues['method']) => {
    setLocalDupMsg('')
    if (activeMethod === 'cash' || !val.trim()) return
    const dup = await checkLocalDuplicateReference(val)
    if (dup) {
      const msg = `Duplicate receipt reference '${dup.reference}' already used on this device — DO NOT RELEASE GOODS.`
      setLocalDupMsg(msg)
      setVerificationMessage(msg)
      return
    }
    const parsed = parseDigitalReceipt(val, activeMethod as 'telebirr' | 'cbe_birr' | 'boa')
    if (!online && parsed) {
      setVerificationMessage(`Offline queue ready (${parsed.provider.toUpperCase()} · Ref ${parsed.reference}). Will verify on reconnect.`)
    }
  }, [online])

  const verifyDigital = useMutation({
    mutationFn: async (variables: { key: string; receipt: string; amount: number }) => {
      const dup = await checkLocalDuplicateReference(variables.receipt)
      if (dup) {
        throw new ApiError(`Duplicate receipt reference '${dup.reference}' already used on this device — DO NOT RELEASE GOODS.`, 409)
      }
      return apiRequest('/api/v1/payments/verify-digital', {
        method: 'POST',
        body: JSON.stringify({ receiptTextOrReference: variables.receipt, expectedAmountEtb: variables.amount }),
      })
    },
    onSuccess: (result, variables) => {
      setLocalDupMsg('')
      const level = readText(asRecord(result), 'evidenceLevel', 'verificationLevel', 'level', 'status')?.toUpperCase()
      if (level === 'L2') { setVerifiedKey(variables.key); setVerificationMessage('L2 receipt confirmed by the server.') }
      else setVerificationMessage(level === 'L4' || level === 'PENDING' ? 'Receipt is pending review; it is not verified yet.' : `Receipt status: ${level ?? 'unconfirmed'}.`)
    },
    onError: (verifyError) => setVerificationMessage(verifyError instanceof ApiError && verifyError.status === 409 ? verifyError.message : verifyError instanceof Error ? verifyError.message : 'Receipt verification failed.'),
  })
  const verificationLevel = readText(asRecord(verifyDigital.data), 'evidenceLevel', 'verificationLevel', 'level', 'status')?.toUpperCase()
  const duplicateReceipt = Boolean(localDupMsg) || (verifyDigital.error instanceof ApiError && verifyDigital.error.status === 409) || verificationLevel === 'DUPLICATE'
  const parsedOfflineDigital = method !== 'cash' ? parseDigitalReceipt(reference, method as 'telebirr' | 'cbe_birr' | 'boa') : null
  const canSubmit = !duplicateReceipt && (method === 'cash' || (online ? verifiedKey === verificationKey : Boolean(parsedOfflineDigital)))

  const handleScan = useCallback((value: string) => {
    form.setValue('reference', value)
    setVerifiedKey('')
    const parsed = parseDigitalReceipt(value, method === 'cash' ? undefined : (method as 'telebirr' | 'cbe_birr' | 'boa'))
    if (parsed?.amountEtb && (!amount || amount <= 0)) {
      form.setValue('amount', parsed.amountEtb)
    }
    setShowScanner(false)
    void checkReferenceLocally(value, method)
  }, [amount, checkReferenceLocally, form, method])
  const closeScanner = useCallback(() => setShowScanner(false), [])

  const submit = form.handleSubmit(async (values) => {
    if (balance != null && balance > 0 && values.amount > balance) { form.setError('amount', { message: 'Repayment cannot exceed the current balance.' }); return }
    if (values.method !== 'cash') {
      const dup = await checkLocalDuplicateReference(values.reference ?? '')
      if (dup) {
        const msg = `Duplicate receipt reference '${dup.reference}' already used on this device — DO NOT RELEASE GOODS.`
        setLocalDupMsg(msg)
        setVerificationMessage(msg)
        return
      }
      if (online && verifiedKey !== verificationKey) {
        setVerificationMessage('Verify this digital receipt at L2 before recording the repayment.')
        return
      }
      if (!online && !parseDigitalReceipt(values.reference ?? '', values.method as 'telebirr' | 'cbe_birr' | 'boa')) {
        setVerificationMessage('Scan a receipt QR code or enter a valid transaction reference.')
        return
      }
    }
    onSave(values)
  })

  return (
    <Modal title={`${t('recordRepayment', language)} · ${readText(customer, 'name', 'businessName') ?? ''}`} onClose={onClose}>
      <form className="form-stack" onSubmit={submit}>
        <div className="repayment-balance"><span>Current balance</span><strong>{formatEtb(balance, language)}</strong></div>
        <label className="form-field"><span>{t('amount', language)}</span><input type="number" min="0.01" step="0.01" max={balance && balance > 0 ? balance : undefined} {...form.register('amount', { valueAsNumber: true, onChange: () => setVerifiedKey('') })} />{form.formState.errors.amount && <small>{form.formState.errors.amount.message ?? 'Enter a positive amount.'}</small>}</label>
        <label className="form-field"><span>{t('paymentMethod', language)}</span><select {...form.register('method', { onChange: (e) => { setVerifiedKey(''); void checkReferenceLocally(reference, e.target.value as RepaymentValues['method']) } })}><option value="cash">Cash</option><option value="telebirr">Telebirr</option><option value="cbe_birr">CBE Birr</option><option value="boa">Bank of Abyssinia (BOA)</option></select></label>
        <label className="form-field"><span>Receipt QR / SMS / reference {method === 'cash' && <small>(optional)</small>}</span><input {...form.register('reference', { onChange: (e) => { setVerifiedKey(''); void checkReferenceLocally(e.target.value, method) } })} /></label>
        {method !== 'cash' && (
          <div className="digital-verify">
            <div className="row-actions" style={{ justifyContent: 'flex-start' }}>
              <Button type="button" size="xs" variant="outline" onClick={() => setShowScanner(true)}><Camera data-icon="inline-start" />Scan QR</Button>
              <Button type="button" size="xs" variant="outline" onClick={() => { form.setValue('reference', SAMPLE_SMS_TELEBIRR); form.setValue('amount', 1250); setVerifiedKey(''); void checkReferenceLocally(SAMPLE_SMS_TELEBIRR, method) }}>Sample 127 Telebirr</Button>
              <Button type="button" size="xs" variant="outline" onClick={() => { form.setValue('reference', SAMPLE_SMS_CBE); form.setValue('amount', 2400); setVerifiedKey(''); void checkReferenceLocally(SAMPLE_SMS_CBE, method) }}>Sample CBE SMS</Button>
            </div>
            {online && (
              <Button type="button" variant="outline" onClick={() => verifyDigital.mutate({ key: verificationKey, receipt: reference.trim(), amount: Number(amount) })} disabled={verifyDigital.isPending || !reference.trim() || Number(amount) <= 0 || Boolean(localDupMsg)}>
                {verifyDigital.isPending ? 'Verifying…' : 'Verify digital receipt'}
              </Button>
            )}
            <span className="form-hint">{online ? 'A digital repayment is recorded after L2 verification.' : 'Offline mode: scanned reference will be locked locally and verified on reconnect.'}</span>
          </div>
        )}
        {verificationMessage && <p className={duplicateReceipt ? 'form-error' : 'form-hint'} role={duplicateReceipt ? 'alert' : 'status'}>{verificationMessage}</p>}
        {!online && <p className="form-hint">Offline repayments are queued locally; server balance reconciles upon sync.</p>}
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving || !canSubmit}>{isSaving ? 'Saving…' : t('recordRepayment', language)}</Button></div>
      </form>
      {showScanner && <ScannerPanel onResult={handleScan} onClose={closeScanner} />}
    </Modal>
  )
}

function RepaymentReceiptModal({ receipt, shopName, language, onClose }: { receipt: RepaymentReceiptData; shopName: string; language: Language; onClose: () => void }) {
  const waPhone = normalizeEthiopianPhone(receipt.customerPhone) ?? ''
  const recorded = receipt.status === 'confirmed'
  const method = receipt.method === 'telebirr'
    ? 'Telebirr / ቴሌብር'
    : receipt.method === 'cbe_birr'
      ? 'CBE Birr / ሲቢኢ ብር'
      : receipt.method === 'boa'
        ? 'Bank of Abyssinia / አቢሲኒያ ባንክ'
        : 'Cash / ጥሬ ገንዘብ'
  const referenceLine = receipt.reference
    ? `Reference / ማጣቀሻ: ${receipt.reference}`
    : `Request ID / የጥያቄ መለያ: ${receipt.requestId}`
  const statusLine = recorded
    ? 'Recorded by server / በሰርቨሩ ተመዝግቧል'
    : 'Pending server confirmation / የሰርቨር ማረጋገጫ ይጠብቃል'
  const whatsappText = [
    shopName,
    'REPAYMENT RECEIPT / የክፍያ ደረሰኝ',
    `Customer / ደንበኛ: ${receipt.customerName}`,
    `Amount / መጠን: ${formatEtb(receipt.amount, language)}`,
    `Method / የክፍያ ዘዴ: ${method}`,
    referenceLine,
    statusLine,
    t('internalSlip', language),
  ].join('\n')

  return (
    <Modal title={recorded ? 'Repayment recorded' : 'Repayment pending sync'} onClose={onClose}>
      <div className="receipt-print" aria-hidden="true">
        <strong>{shopName}</strong><span>DAILY CLOSE · 58 mm</span><span>REPAYMENT / የክፍያ ደረሰኝ</span>
        <span>{receipt.customerName}</span><span>{formatEtb(receipt.amount, language)}</span><span>{method}</span>
        <span>{receipt.reference ?? receipt.requestId}</span><span>{statusLine}</span>
        <small>{t('internalSlip', language)}</small>
      </div>
      <div className="receipt-paper">
        <div className="receipt-brand">{shopName}</div>
        <div className="receipt-reference">REPAYMENT / የክፍያ ደረሰኝ</div>
        <div>{receipt.customerName}</div>
        <div className="receipt-total"><span>Amount / መጠን</span><strong>{formatEtb(receipt.amount, language)}</strong></div>
        <div>{method}</div>
        <div>{referenceLine}</div>
        <p>{statusLine}</p>
        <small>{t('internalSlip', language)}</small>
      </div>
      <div className="modal-actions">
        <Button variant="outline" onClick={() => window.print()}>{t('printReceipt', language)}</Button>
        <Button onClick={() => window.open(`https://wa.me/${waPhone}?text=${encodeURIComponent(whatsappText)}`, '_blank', 'noopener,noreferrer')}>{t('whatsappReceipt', language)}</Button>
      </div>
    </Modal>
  )
}

function SupplierModal({ language, isSaving, error, onClose, onSave }: {
  language: Language; isSaving: boolean; error: unknown; onClose: () => void; onSave: (values: SupplierValues) => void
}) {
  const form = useForm<SupplierValues>({
    resolver: zodResolver(supplierSchema),
    defaultValues: { name: '', phone: '', tinNumber: '', leadTimeDays: 7, paymentTermsDays: 0 },
  })
  return (
    <Modal title={t('addSupplier', language)} onClose={onClose}>
      <form className="form-stack" onSubmit={form.handleSubmit(onSave)}>
        <label className="form-field"><span>Supplier name</span><input {...form.register('name')} autoFocus />{form.formState.errors.name && <small>Enter the supplier&apos;s name.</small>}</label>
        <div className="form-row">
          <label className="form-field"><span>{t('phone', language)} (optional)</span><input {...form.register('phone')} inputMode="tel" /></label>
          <label className="form-field"><span>TIN number (optional)</span><input {...form.register('tinNumber')} /></label>
        </div>
        <div className="form-row">
          <label className="form-field"><span>Lead time (days)</span><input type="number" min="1" max="365" {...form.register('leadTimeDays', { valueAsNumber: true })} /></label>
          <label className="form-field"><span>Payment terms (days)</span><input type="number" min="0" max="365" {...form.register('paymentTermsDays', { valueAsNumber: true })} /></label>
        </div>
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}>{isSaving ? 'Saving…' : t('save', language)}</Button></div>
      </form>
    </Modal>
  )
}
