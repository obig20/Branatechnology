'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownRight, ArrowRight, ArrowUpRight, BarChart3, Boxes, CircleDollarSign, ClipboardList, PackageSearch, ShoppingBag, Wallet } from 'lucide-react'
import { useMemo, useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, PageIntro, Panel, StatusChip } from '@/components/shared'
import { apiRequest, asArray, asRecord, formatEtb, readNumber, readText } from '@/lib/api'
import { formatBilingualDate } from '@/calendar'
import { t, type Language } from '@/lib/i18n'

type DashboardProps = { language: Language; onNavigate: (view: string) => void; globalSearch: string; canVoid: boolean; canManageInventory: boolean }

function MetricCard({ label, value, icon: Icon, tone = 'blue', detail }: {
  label: string; value: string; icon: typeof Wallet; tone?: string; detail?: string | null
}) {
  return (
    <Panel className="metric-card">
      <div className="metric-top"><span>{label}</span><span className={`metric-icon metric-${tone}`}><Icon aria-hidden="true" /></span></div>
      <strong className="metric-value">{value}</strong>
      {detail && <span className="metric-detail">{detail}</span>}
    </Panel>
  )
}

export function TodayView({ language, onNavigate, canManageInventory }: DashboardProps) {
  const queryClient = useQueryClient()
  const [seedNotice, setSeedNotice] = useState<string | null>(null)

  const dashboard = useQuery({ queryKey: ['dashboard-today'], queryFn: () => apiRequest('/api/v1/dashboard/today'), retry: false })
  const preview = useQuery({ queryKey: ['daily-close-preview'], queryFn: () => apiRequest('/api/v1/daily-close/preview'), retry: false })
  const shiftSummary = useQuery({ queryKey: ['pos-shift-summary'], queryFn: () => apiRequest('/api/v1/pos/shift-summary'), retry: false })
  const productsQuery = useQuery({
    queryKey: ['inventory-products'],
    queryFn: () => apiRequest('/api/v1/inventory/products'),
    enabled: canManageInventory,
    retry: false,
  })

  const seed = useMutation({
    mutationFn: () => apiRequest('/api/v1/inventory/seed-starter-pack', { method: 'POST', body: JSON.stringify({}) }),
    onSuccess: async (res) => {
      const rec = asRecord(res)
      const count = readNumber(rec, 'products_created')
      setSeedNotice(rec.already_populated ? 'Shop catalog already populated.' : `Loaded Sample Shop Pack (${count ?? 5} products).`)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['dashboard-today'] }),
        queryClient.invalidateQueries({ queryKey: ['inventory-dashboard'] }),
        queryClient.invalidateQueries({ queryKey: ['inventory-products'] }),
        queryClient.invalidateQueries({ queryKey: ['pos-catalog'] }),
        queryClient.invalidateQueries({ queryKey: ['retailers'] }),
      ])
    },
  })

  const dashRec = asRecord(dashboard.data)
  const prevRec = asRecord(preview.data)
  const shiftRec = asRecord(shiftSummary.data)
  const tenderShares = asArray(shiftRec, 'tenderBreakdown')
  const topSkus = asArray(shiftRec, 'topSellingSkus')
  const stockAlerts = asArray(shiftRec, 'stockAlerts')
  const topOverdue = asArray(dashRec, 'topOverdue')
  const catalogProducts = asArray(productsQuery.data, 'products', 'items')

  const chartSeries = useMemo(() => {
    if (topSkus.length) {
      return topSkus.map((item) => {
        const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
        return {
          label: readText(row, 'name', 'sku') ?? 'Item',
          amount: readNumber(row, 'revenueEtb') ?? 0,
        }
      })
    }
    return tenderShares.map((item) => {
      const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
      return {
        label: readText(row, 'paymentMethod') ?? 'Tender',
        amount: readNumber(row, 'totalEtb') ?? 0,
      }
    })
  }, [tenderShares, topSkus])

  if (dashboard.isPending) return <LoadingState label="Loading today's business summary…" />
  if (dashboard.isError) return <><PageIntro title={t('today', language)} description={t('businessOverview', language)} /><ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} /></>

  const totalSalesEtb = readNumber(shiftRec, 'totalSalesEtb') ?? readNumber(prevRec, 'grossSalesEtb') ?? 0
  const cashCollectedEtb = readNumber(prevRec, 'cashInflowsEtb') ?? readNumber(prevRec, 'expectedCashEtb') ?? 0
  const digitalPaymentsEtb = (readNumber(prevRec, 'expectedTelebirrEtb') ?? 0) + (readNumber(prevRec, 'expectedCbeEtb') ?? 0)
  const creditSalesEtb = readNumber(prevRec, 'creditIssuedEtb') ?? 0
  const expensesEtb = readNumber(prevRec, 'totalExpensesEtb') ?? 0
  const outstandingCreditEtb = readNumber(dashRec, 'totalOwed') ?? 0
  const overdueTotalEtb = readNumber(dashRec, 'overdueTotal') ?? 0
  const hasEmptyCatalog = canManageInventory && productsQuery.isSuccess && catalogProducts.length === 0
  const dateBilingual = formatBilingualDate(new Date())

  return (
    <div className="view-stack">
      <PageIntro title={`${t('welcome', language)}.`} description={t('businessOverview', language)} action={<span className="today-note">{dateBilingual}</span>} />
      {seedNotice && <div className="inline-alert" role="status">{seedNotice}<button onClick={() => setSeedNotice(null)} aria-label="Dismiss">×</button></div>}

      <div className="metrics-grid">
        <MetricCard label={t('totalSales', language)} value={formatEtb(totalSalesEtb, language)} icon={CircleDollarSign} tone="blue" detail={`${readNumber(shiftRec, 'totalTransactions') ?? 0} sales today`} />
        <MetricCard label={t('cashCollected', language)} value={formatEtb(cashCollectedEtb, language)} icon={Wallet} tone="mint" />
        <MetricCard label={t('digitalPayments', language)} value={formatEtb(digitalPaymentsEtb, language)} icon={ArrowUpRight} tone="violet" />
        <MetricCard label={t('creditSales', language)} value={formatEtb(creditSalesEtb, language)} icon={ArrowDownRight} tone="amber" />
        <MetricCard label={t('expensesToday', language)} value={formatEtb(expensesEtb, language)} icon={ClipboardList} tone="rose" />
        <MetricCard label={t('outstandingCredit', language)} value={formatEtb(outstandingCreditEtb, language)} icon={ShoppingBag} tone="slate" detail={overdueTotalEtb > 0 ? `${formatEtb(overdueTotalEtb, language)} overdue` : null} />
      </div>

      <div className="dashboard-grid">
        <Panel className="chart-panel">
          <div className="panel-heading"><div><p className="eyebrow">LIVE LEDGER</p><h2>{t('salesPerformance', language)}</h2></div><StatusChip tone="good">Today</StatusChip></div>
          {chartSeries.length ? (
            <div className="chart-frame" aria-label={t('salesPerformance', language)}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartSeries} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
                  <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                  <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} />
                  <YAxis axisLine={false} tickLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} />
                  <Tooltip formatter={(value) => formatEtb(Number(value), language)} contentStyle={{ borderRadius: 12, borderColor: 'var(--border)', background: 'var(--panel)' }} />
                  <Line type="monotone" dataKey="amount" stroke="var(--accent-strong)" strokeWidth={2.5} dot={{ r: 3 }} activeDot={{ r: 5 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : <EmptyState title={t('noData', language)} description="Sales performance appears after transactions are recorded." />}
        </Panel>

        <Panel className="quick-panel">
          <div className="panel-heading"><div><p className="eyebrow">SHORTCUTS</p><h2>Quick actions</h2></div></div>
          <div className="quick-actions">
            <button className="quick-action" onClick={() => onNavigate('pos')}><span className="quick-icon mint"><ShoppingBag /></span><span><strong>New sale</strong><small>Open the checkout</small></span><ArrowRight /></button>
            {canManageInventory && <button className="quick-action" onClick={() => onNavigate('inventory')}><span className="quick-icon blue"><Boxes /></span><span><strong>Update stock</strong><small>Manage your catalog</small></span><ArrowRight /></button>}
            <button className="quick-action" onClick={() => onNavigate('daily-close')}><span className="quick-icon amber"><ClipboardList /></span><span><strong>Close the day</strong><small>Reconcile your drawer</small></span><ArrowRight /></button>
            <button className="quick-action" onClick={() => onNavigate('payments')}><span className="quick-icon violet"><PackageSearch /></span><span><strong>Verify payment</strong><small>Check 127 / CBE SMS</small></span><ArrowRight /></button>
            <button className="quick-action" onClick={() => onNavigate('reports')}><span className="quick-icon blue"><BarChart3 /></span><span><strong>{t('reports', language)}</strong><small>Profit, margin &amp; dead stock</small></span><ArrowRight /></button>
          </div>
        </Panel>
      </div>

      <div className="dashboard-grid dashboard-lower">
        <Panel>
          <div className="panel-heading"><div><p className="eyebrow">DEFTER WATCH</p><h2>Overdue &amp; credit balances</h2></div><Button variant="ghost" size="sm" onClick={() => onNavigate('credit')}>{t('seeAll', language)}<ArrowRight data-icon="inline-end" /></Button></div>
          {topOverdue.length ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Customer</th><th>Phone</th><th>Overdue</th><th className="align-right">Owed</th></tr></thead>
                <tbody>
                  {topOverdue.slice(0, 6).map((item, index) => {
                    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                    return (
                      <tr key={readText(row, 'id') ?? String(index)}>
                        <td className="table-primary">{readText(row, 'name') ?? '—'}</td>
                        <td>{readText(row, 'phone') ?? '—'}</td>
                        <td><StatusChip tone={(readNumber(row, 'overdueDays') ?? 0) > 0 ? 'warning' : 'neutral'}>{readNumber(row, 'overdueDays') ?? 0}d</StatusChip></td>
                        <td className="align-right table-primary">{formatEtb(readNumber(row, 'owed'), language)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : <EmptyState title="No credit customers overdue" description="Customers carrying open credit balances appear here." />}
        </Panel>

        <Panel>
          <div className="panel-heading"><div><p className="eyebrow">STOCK WATCH</p><h2>{t('lowStock', language)}</h2></div>{canManageInventory && <Button variant="ghost" size="sm" onClick={() => onNavigate('inventory')}>{t('seeAll', language)}<ArrowRight data-icon="inline-end" /></Button>}</div>
          {stockAlerts.length ? (
            <div className="stock-watch-list">
              {stockAlerts.slice(0, 5).map((item, index) => {
                const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                return (
                  <div className="stock-watch-row" key={String(row.productId ?? row.id ?? index)}>
                    <span className="stock-watch-mark"><Boxes /></span>
                    <span className="stock-watch-name"><strong>{readText(row, 'name', 'productName') ?? '—'}</strong><small>{readText(row, 'sku') ?? '—'}</small></span>
                    <StatusChip tone="warning">{readNumber(row, 'onHand', 'quantity', 'stock') ?? 0} left</StatusChip>
                  </div>
                )
              })}
            </div>
          ) : <EmptyState title="Stock levels look clear" description="Low-stock alerts are based on your live inventory." />}
        </Panel>
      </div>

      {hasEmptyCatalog && (
        <Panel className="starter-pack">
          <span className="starter-mark"><Boxes /></span>
          <div>
            <strong>Your shop is ready for its first catalog.</strong>
            <p>Load 5 Ethiopian retail SKUs &amp; 2 sample customers to test checkout right away.</p>
          </div>
          <Button onClick={() => seed.mutate()} disabled={seed.isPending}>
            {seed.isPending ? 'Loading…' : `${t('loadSample', language)} / የሙከራ ዕቃዎችን ጫን`}
          </Button>
        </Panel>
      )}
      {seed.isError && <p className="form-error" role="alert">{seed.error.message}</p>}
    </div>
  )
}
