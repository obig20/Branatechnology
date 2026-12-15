'use client'

import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, BarChart3, ChevronLeft, ChevronRight, Download, PackageCheck, ShieldAlert, TrendingUp } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, PageIntro, Panel, StatusChip } from '@/components/shared'
import { apiRequest, asArray, asRecord, formatEtb, readNumber, readText } from '@/lib/api'
import { formatEthiopian } from '@/calendar'
import { t, type Language } from '@/lib/i18n'

type ReportTab = 'overview' | 'profit' | 'stock' | 'reorder' | 'compliance'

function addDays(isoDate: string, delta: number) {
  const [y, m, d] = isoDate.split('-').map(Number)
  const dt = new Date(Date.UTC(y, (m || 1) - 1, (d || 1) + delta))
  return dt.toISOString().slice(0, 10)
}

function escapeCsvCell(value: unknown) {
  const str = String(value ?? '')
  const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str
  return `"${safe.replace(/"/g, '""')}"`
}

function downloadCsv(filename: string, headers: string[], rows: Array<Array<string | number>>) {
  const lines = [headers.map(escapeCsvCell).join(',')]
  for (const row of rows) lines.push(row.map(escapeCsvCell).join(','))
  const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

export function ReportsView({ language, canSeeCost, canAudit, shopName }: {
  language: Language
  canSeeCost: boolean
  canAudit: boolean
  shopName: string
}) {
  const todayIso = useMemo(() => new Date().toISOString().slice(0, 10), [])
  const [shiftDate, setShiftDate] = useState(todayIso)
  const [periodDays, setPeriodDays] = useState<7 | 30 | 90>(30)
  const [tab, setTab] = useState<ReportTab>('overview')

  const startDate = useMemo(() => addDays(shiftDate, -(periodDays - 1)), [periodDays, shiftDate])
  const ethDate = useMemo(() => {
    const [y, m, d] = shiftDate.split('-').map(Number)
    return formatEthiopian(new Date(y, (m || 1) - 1, d || 1, 12, 0, 0), language)
  }, [language, shiftDate])

  // Queries common across all roles
  const shiftSummary = useQuery({
    queryKey: ['report-shift-summary', shiftDate],
    queryFn: () => apiRequest(`/api/v1/pos/shift-summary?date_str=${encodeURIComponent(shiftDate)}`),
    retry: false,
  })
  const dailyClose = useQuery({
    queryKey: ['report-daily-close', shiftDate],
    queryFn: () => apiRequest(`/api/v1/daily-close/preview?shift_date=${encodeURIComponent(shiftDate)}`),
    retry: false,
  })

  // Privileged inventory & financial reports (Owner, Manager, Storekeeper)
  const invDashboard = useQuery({
    queryKey: ['report-inv-dashboard', startDate, shiftDate],
    queryFn: () => apiRequest(`/api/v1/inventory/dashboard?start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(shiftDate)}`),
    enabled: canSeeCost,
    retry: false,
  })
  const profitability = useQuery({
    queryKey: ['report-profitability', startDate, shiftDate],
    queryFn: () => apiRequest(`/api/v1/inventory/profitability?start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(shiftDate)}&limit=50`),
    enabled: canSeeCost && (tab === 'profit' || tab === 'overview' || tab === 'compliance'),
    retry: false,
  })
  const velocity = useQuery({
    queryKey: ['report-velocity', periodDays],
    queryFn: () => apiRequest(`/api/v1/inventory/velocity?days=${periodDays}`),
    enabled: canSeeCost && tab === 'stock',
    retry: false,
  })
  const deadStock = useQuery({
    queryKey: ['report-dead-stock', periodDays],
    queryFn: () => apiRequest(`/api/v1/inventory/dead-stock?days_inactive=${Math.max(14, periodDays)}`),
    enabled: canSeeCost && tab === 'stock',
    retry: false,
  })
  const replenishment = useQuery({
    queryKey: ['report-replenishment', periodDays],
    queryFn: () => apiRequest(`/api/v1/inventory/replenishment?velocity_days=${periodDays}`),
    enabled: canSeeCost && tab === 'reorder',
    retry: false,
  })
  const expiring = useQuery({
    queryKey: ['report-expiring'],
    queryFn: () => apiRequest('/api/v1/inventory/expiring-batches?days_threshold=90'),
    enabled: canSeeCost && tab === 'reorder',
    retry: false,
  })
  const marginAlerts = useQuery({
    queryKey: ['report-margin-alerts'],
    queryFn: () => apiRequest('/api/v1/inventory/margin-alerts'),
    enabled: canSeeCost && (tab === 'profit' || tab === 'overview'),
    retry: false,
  })
  const leakageAudit = useQuery({
    queryKey: ['report-leakage-audit', shiftDate],
    queryFn: () => apiRequest(`/api/v1/payments/digital-leakage-audit?as_of_date=${encodeURIComponent(shiftDate)}`),
    enabled: canAudit,
    retry: false,
  })

  const shiftRec = asRecord(shiftSummary.data)
  const dcRec = asRecord(dailyClose.data)
  const invRec = asRecord(asRecord(invDashboard.data).kpis)
  const auditRec = asRecord(leakageAudit.data)
  const prodProfit = asArray(profitability.data, 'products')
  const skuOverview = asArray(profitability.data, 'sku_overview')
  const catProfit = asArray(profitability.data, 'categories')
  const velRows = asArray(velocity.data, 'sales_velocity')
  const deadRows = asArray(deadStock.data, 'dead_stock')
  const reorderRows = asArray(replenishment.data, 'recommendations')
  const expiryRows = asArray(expiring.data, 'expiring_batches')
  const mAlerts = asArray(marginAlerts.data, 'alerts')
  const topSkus = asArray(shiftRec, 'topSellingSkus')

  const profitChartData = useMemo(() => prodProfit.slice(0, 6).map((item) => {
    const r = item as Record<string, unknown>
    return {
      name: (readText(r, 'name', 'sku') ?? 'Item').slice(0, 14),
      profit: (readNumber(r, 'gross_profit_santim') ?? 0) / 100,
    }
  }), [prodProfit])

  const exportProfitCsv = () => {
    downloadCsv(
      `${shopName.replace(/[^a-z0-9]/gi, '_')}_profitability_${startDate}_to_${shiftDate}.csv`,
      ['SKU', 'Product', 'Units Sold', 'Revenue (ETB)', 'COGS (ETB)', 'Gross Profit (ETB)', 'Margin %'],
      prodProfit.map((item) => {
        const r = item as Record<string, unknown>
        return [
          readText(r, 'sku') ?? '',
          readText(r, 'name') ?? '',
          readNumber(r, 'units_sold') ?? 0,
          ((readNumber(r, 'revenue_santim') ?? 0) / 100).toFixed(2),
          ((readNumber(r, 'cogs_santim') ?? 0) / 100).toFixed(2),
          ((readNumber(r, 'gross_profit_santim') ?? 0) / 100).toFixed(2),
          readNumber(r, 'gross_margin_percentage') ?? 0,
        ]
      }),
    )
  }

  const exportDailyCsv = () => {
    downloadCsv(
      `${shopName.replace(/[^a-z0-9]/gi, '_')}_daily_summary_${shiftDate}.csv`,
      ['Shift Date', 'Ethiopian Date', 'Gross Sales (ETB)', 'Expected Cash (ETB)', 'Telebirr (ETB)', 'CBE (ETB)', 'Credit Issued (ETB)', 'Credit Repaid (ETB)', 'Expenses (ETB)'],
      [[
        shiftDate,
        ethDate,
        (readNumber(dcRec, 'grossSalesEtb') ?? 0).toFixed(2),
        (readNumber(dcRec, 'expectedCashEtb') ?? 0).toFixed(2),
        (readNumber(dcRec, 'expectedTelebirrEtb') ?? 0).toFixed(2),
        (readNumber(dcRec, 'expectedCbeEtb') ?? 0).toFixed(2),
        (readNumber(dcRec, 'creditIssuedEtb') ?? 0).toFixed(2),
        (readNumber(dcRec, 'creditRepaidEtb') ?? 0).toFixed(2),
        (readNumber(dcRec, 'totalExpensesEtb') ?? 0).toFixed(2),
      ]],
    )
  }

  if (shiftSummary.isPending && dailyClose.isPending) return <LoadingState label="Loading shop reports…" />
  if (shiftSummary.isError && dailyClose.isError) return <><PageIntro title={t('reports', language)} /><ErrorState error={shiftSummary.error} onRetry={() => { void shiftSummary.refetch(); void dailyClose.refetch() }} /></>

  return (
    <div className="view-stack">
      <PageIntro
        title={t('reports', language)}
        description={`${ethDate} · Daily cash close, profitability, velocity, dead stock, and reorder reports.`}
        action={
          <div className="date-stepper" aria-label="Shift date selector">
            <button type="button" className="date-step-btn" onClick={() => setShiftDate(addDays(shiftDate, -1))} aria-label="Previous day"><ChevronLeft className="size-4" /></button>
            <input type="date" value={shiftDate} max={todayIso} onChange={(e) => { if (e.target.value) setShiftDate(e.target.value) }} />
            <button type="button" className="date-step-btn" disabled={shiftDate >= todayIso} onClick={() => setShiftDate(addDays(shiftDate, 1))} aria-label="Next day"><ChevronRight className="size-4" /></button>
          </div>
        }
      />

      <div className="ux-toolbar">
        <div className="tab-strip" role="tablist" aria-label="Report categories">
          <button type="button" role="tab" aria-selected={tab === 'overview'} className={`tab-pill${tab === 'overview' ? ' is-active' : ''}`} onClick={() => setTab('overview')}>Daily &amp; Overview</button>
          {canSeeCost && <button type="button" role="tab" aria-selected={tab === 'profit'} className={`tab-pill${tab === 'profit' ? ' is-active' : ''}`} onClick={() => setTab('profit')}>Profit &amp; Margin</button>}
          {canSeeCost && <button type="button" role="tab" aria-selected={tab === 'stock'} className={`tab-pill${tab === 'stock' ? ' is-active' : ''}`} onClick={() => setTab('stock')}>Stock &amp; Dead Capital</button>}
          {canSeeCost && <button type="button" role="tab" aria-selected={tab === 'reorder'} className={`tab-pill${tab === 'reorder' ? ' is-active' : ''}`} onClick={() => setTab('reorder')}>Reorder &amp; Expiry</button>}
          <button type="button" role="tab" aria-selected={tab === 'compliance'} className={`tab-pill${tab === 'compliance' ? ' is-active' : ''}`} onClick={() => setTab('compliance')}>Export &amp; Non-Fiscal</button>
        </div>

        {canSeeCost && (
          <div className="tab-strip" role="group" aria-label="Analytics period">
            {([7, 30, 90] as const).map((d) => (
              <button key={d} type="button" className={`tab-pill${periodDays === d ? ' is-active' : ''}`} onClick={() => setPeriodDays(d)}>{d}d</button>
            ))}
          </div>
        )}
      </div>

      {tab === 'overview' && (
        <>
          <div className="metrics-grid">
            <Panel className="metric-card">
              <div className="metric-top"><span>Shift Gross Sales ({shiftDate})</span><span className="metric-icon metric-blue"><BarChart3 /></span></div>
              <strong className="metric-value">{formatEtb(readNumber(dcRec, 'grossSalesEtb'), language)}</strong>
              <span className="metric-detail">{readNumber(shiftRec, 'totalTransactions') ?? 0} POS transactions</span>
            </Panel>
            <Panel className="metric-card">
              <div className="metric-top"><span>Expected Drawer Cash</span><span className="metric-icon metric-mint"><PackageCheck /></span></div>
              <strong className="metric-value">{formatEtb(readNumber(dcRec, 'expectedCashEtb'), language)}</strong>
              <span className="metric-detail">Expenses: {formatEtb(readNumber(dcRec, 'totalExpensesEtb'), language)}</span>
            </Panel>
            {canSeeCost && (
              <>
                <Panel className="metric-card">
                  <div className="metric-top"><span>{periodDays}d Gross Profit</span><span className="metric-icon metric-violet"><TrendingUp /></span></div>
                  <strong className="metric-value">{formatEtb((readNumber(invRec, 'period_gross_profit_santim') ?? 0) / 100, language)}</strong>
                  <span className="metric-detail">Margin: {readNumber(invRec, 'period_gross_margin_percentage') ?? 0}%</span>
                </Panel>
                <Panel className="metric-card">
                  <div className="metric-top"><span>Stock Value (Cost / Retail)</span><span className="metric-icon metric-slate"><BarChart3 /></span></div>
                  <strong className="metric-value">{formatEtb((readNumber(invRec, 'total_stock_value_cost_santim') ?? 0) / 100, language)}</strong>
                  <span className="metric-detail">Retail: {formatEtb((readNumber(invRec, 'total_stock_value_retail_santim') ?? 0) / 100, language)}</span>
                </Panel>
              </>
            )}
          </div>

          {canAudit && (
            <Panel className="table-panel">
              <div className="panel-heading"><div><p className="eyebrow">DIGITAL AUDIT</p><h2>Telebirr &amp; CBE Leakage Check ({shiftDate})</h2></div><StatusChip tone={(readNumber(auditRec, 'unverifiedCount') ?? 0) > 0 ? 'warning' : 'good'}>{readNumber(auditRec, 'leakageRiskRatePercent') ?? 0}% Risk</StatusChip></div>
              <div className="repayment-balance">
                <span>Total Digital Volume: <strong>{formatEtb(readNumber(auditRec, 'totalDigitalVolumeEtb'), language)}</strong></span>
                <span>L2 Verified: <strong>{formatEtb(readNumber(auditRec, 'verifiedDigitalVolumeEtb'), language)}</strong></span>
                <span>Unverified: <strong>{formatEtb(readNumber(auditRec, 'unverifiedDigitalVolumeEtb'), language)}</strong></span>
              </div>
            </Panel>
          )}

          <div className="reports-charts-grid">
            <Panel>
              <div className="panel-heading"><div><p className="eyebrow">ITEM SALES</p><h2>Top Selling SKUs ({shiftDate})</h2></div></div>
              {topSkus.length ? (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead><tr><th>SKU</th><th>Item</th><th>Units</th><th className="align-right">Revenue</th></tr></thead>
                    <tbody>
                      {topSkus.map((item, idx) => {
                        const r = item as Record<string, unknown>
                        return <tr key={readText(r, 'productId', 'sku') ?? String(idx)}><td>{readText(r, 'sku') ?? '—'}</td><td className="table-primary">{readText(r, 'name') ?? '—'}</td><td>{readNumber(r, 'unitsSold') ?? 0}</td><td className="align-right table-primary">{formatEtb(readNumber(r, 'revenueEtb'), language)}</td></tr>
                      })}
                    </tbody>
                  </table>
                </div>
              ) : <EmptyState title="No item sales on this date" />}
            </Panel>

            {canSeeCost && (
              <Panel>
                <div className="panel-heading"><div><p className="eyebrow">MARGIN WATCH</p><h2>Pricing Risk Alerts</h2></div></div>
                {mAlerts.length ? (
                  <div className="stock-watch-list">
                    {mAlerts.slice(0, 6).map((item, idx) => {
                      const r = item as Record<string, unknown>
                      return (
                        <div className="stock-watch-row" key={readText(r, 'product_id', 'sku') ?? String(idx)}>
                          <span className="stock-watch-mark"><AlertTriangle /></span>
                          <span className="stock-watch-name"><strong>{readText(r, 'name') ?? '—'}</strong><small>{readText(r, 'message') ?? ''}</small></span>
                          <StatusChip tone={readText(r, 'severity') === 'CRITICAL' ? 'danger' : 'warning'}>{readNumber(r, 'gross_margin_percentage') ?? 0}%</StatusChip>
                        </div>
                      )
                    })}
                  </div>
                ) : <EmptyState title="Healthy margins across catalog" description="No SKUs selling below cost or <5% thin margin." />}
              </Panel>
            )}
          </div>
        </>
      )}

      {tab === 'profit' && canSeeCost && (
        <div className="view-stack">
          <Panel className="chart-panel">
            <div className="panel-heading">
              <div><p className="eyebrow">{periodDays}-DAY PROFITABILITY</p><h2>Gross Profit by Product</h2></div>
              <Button variant="outline" size="sm" onClick={exportProfitCsv} disabled={!prodProfit.length}><Download data-icon="inline-start" />Export CSV</Button>
            </div>
            {profitChartData.length ? (
              <div className="chart-frame">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={profitChartData} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
                    <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                    <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} />
                    <YAxis axisLine={false} tickLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} />
                    <Tooltip formatter={(value) => formatEtb(Number(value), language)} contentStyle={{ borderRadius: 12, borderColor: 'var(--border)', background: 'var(--panel)' }} />
                    <Bar dataKey="profit" fill="var(--accent-strong)" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : <EmptyState title="No product profitability data in this window" />}
          </Panel>

          <Panel className="table-panel">
            <div className="panel-heading"><div><p className="eyebrow">BUYING &amp; MARGIN</p><h2>SKU Profitability &amp; Velocity ({startDate} → {shiftDate})</h2></div></div>
            {profitability.isPending ? <LoadingState label="Computing product margins…" /> : (skuOverview.length || prodProfit.length) ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Product</th><th>Units</th><th>Velocity</th><th>Revenue</th><th>COGS</th><th>Gross Profit</th><th>Margin %</th><th>Status</th></tr></thead>
                  <tbody>
                    {(skuOverview.length ? skuOverview : prodProfit).map((item, idx) => {
                      const r = item as Record<string, unknown>
                      const pct = readNumber(r, 'gross_margin_percentage') ?? 0
                      const vel = readNumber(r, 'daily_velocity')
                      const isDead = Boolean(r.is_dead_stock)
                      const velStatus = readText(r, 'velocity_status') ?? (isDead ? 'DEAD_STOCK' : 'HEALTHY')
                      return (
                        <tr key={readText(r, 'product_id', 'sku') ?? String(idx)}>
                          <td className="table-primary">{readText(r, 'name') ?? '—'}<small style={{ display: 'block' }}>{readText(r, 'sku') ?? ''}</small></td>
                          <td>{readNumber(r, 'units_sold') ?? 0}</td>
                          <td>{vel != null ? `${vel}/day` : '—'}</td>
                          <td>{formatEtb((readNumber(r, 'revenue_santim') ?? 0) / 100, language)}</td>
                          <td>{formatEtb((readNumber(r, 'cogs_santim') ?? 0) / 100, language)}</td>
                          <td className="table-primary">{formatEtb((readNumber(r, 'gross_profit_santim') ?? 0) / 100, language)}</td>
                          <td><StatusChip tone={pct < 5 ? 'danger' : pct >= 20 ? 'good' : 'warning'}>{pct}%</StatusChip></td>
                          <td><StatusChip tone={isDead || velStatus === 'CRITICAL_LOW' || velStatus === 'OUT_OF_STOCK' ? 'warning' : 'good'}>{velStatus.replaceAll('_', ' ')}</StatusChip></td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState title="No completed sales in selected date window" />}
          </Panel>

          {catProfit.length > 0 && (
            <Panel className="table-panel">
              <div className="panel-heading"><div><p className="eyebrow">CATEGORIES</p><h2>Category Profitability</h2></div></div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Category</th><th>Units</th><th>Revenue</th><th>Gross Profit</th><th>Margin %</th></tr></thead>
                  <tbody>
                    {catProfit.map((item, idx) => {
                      const r = item as Record<string, unknown>
                      return <tr key={readText(r, 'category_id') ?? String(idx)}><td className="table-primary">{readText(r, 'name') ?? '—'}</td><td>{readNumber(r, 'units_sold') ?? 0}</td><td>{formatEtb((readNumber(r, 'revenue_santim') ?? 0) / 100, language)}</td><td className="table-primary">{formatEtb((readNumber(r, 'gross_profit_santim') ?? 0) / 100, language)}</td><td>{readNumber(r, 'gross_margin_percentage') ?? 0}%</td></tr>
                    })}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
        </div>
      )}

      {tab === 'stock' && canSeeCost && (
        <div className="view-stack">
          <div className="credit-summary">
            <Panel className="credit-total-card"><span className="summary-icon"><ShieldAlert /></span><span><small>Trapped Capital in Dead Stock</small><strong>{formatEtb((readNumber(asRecord(deadStock.data), 'total_trapped_capital_santim') ?? 0) / 100, language)}</strong></span></Panel>
            <Panel className="credit-summary-note"><strong>Stock Rotation Health</strong><p>Products with zero sales in {Math.max(14, periodDays)}+ days tie up cash you could move into fast-selling staples.</p></Panel>
          </div>

          <Panel className="table-panel">
            <div className="panel-heading"><div><p className="eyebrow">VELOCITY &amp; DIR</p><h2>Stock Turnover Velocity ({periodDays}d)</h2></div></div>
            {velocity.isPending ? <LoadingState label="Analyzing sales velocity…" /> : velRows.length ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Product</th><th>On Hand</th><th>Sold ({periodDays}d)</th><th>Daily Rate</th><th>Days Left</th><th>Status</th></tr></thead>
                  <tbody>
                    {velRows.map((item, idx) => {
                      const r = item as Record<string, unknown>
                      const st = readText(r, 'status') ?? 'HEALTHY'
                      const tone = st === 'OUT_OF_STOCK' || st === 'CRITICAL_LOW' ? 'danger' : st === 'LOW_STOCK' || st === 'DEAD_STOCK' ? 'warning' : 'good'
                      return (
                        <tr key={readText(r, 'product_id', 'sku') ?? String(idx)}>
                          <td className="table-primary">{readText(r, 'name') ?? '—'}<small style={{ display: 'block' }}>{readText(r, 'sku') ?? ''}</small></td>
                          <td>{readNumber(r, 'on_hand') ?? 0}</td>
                          <td>{readNumber(r, 'units_sold_in_period') ?? 0}</td>
                          <td>{readNumber(r, 'daily_velocity') ?? 0}/day</td>
                          <td>{readNumber(r, 'days_of_inventory_remaining') ?? '—'}</td>
                          <td><StatusChip tone={tone}>{st.replaceAll('_', ' ')}</StatusChip></td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState title="No products in inventory yet" />}
          </Panel>

          <Panel className="table-panel">
            <div className="panel-heading"><div><p className="eyebrow">SLOW MOVING</p><h2>Dead Stock Capital Report</h2></div></div>
            {deadStock.isPending ? <LoadingState label="Checking slow-moving stock…" /> : deadRows.length ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Product</th><th>On Hand</th><th>Unit Cost</th><th className="align-right">Trapped Capital</th></tr></thead>
                  <tbody>
                    {deadRows.map((item, idx) => {
                      const r = item as Record<string, unknown>
                      return <tr key={readText(r, 'product_id', 'sku') ?? String(idx)}><td className="table-primary">{readText(r, 'name') ?? '—'}</td><td>{readNumber(r, 'on_hand') ?? 0}</td><td>{formatEtb((readNumber(r, 'unit_cost_santim') ?? 0) / 100, language)}</td><td className="align-right table-primary">{formatEtb((readNumber(r, 'trapped_capital_santim') ?? 0) / 100, language)}</td></tr>
                    })}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState title="Zero dead stock detected" description="Every stocked product had recent movement." />}
          </Panel>
        </div>
      )}

      {tab === 'reorder' && canSeeCost && (
        <div className="view-stack">
          <div className="credit-summary">
            <Panel className="credit-total-card"><span className="summary-icon"><PackageCheck /></span><span><small>Estimated Reorder Budget</small><strong>{formatEtb((readNumber(asRecord(replenishment.data), 'total_estimated_reorder_cost_santim') ?? 0) / 100, language)}</strong></span></Panel>
            <Panel className="credit-total-card"><span className="summary-icon"><AlertTriangle /></span><span><small>Expiring Stock at Risk (&lt;90d)</small><strong>{formatEtb((readNumber(asRecord(expiring.data), 'total_at_risk_value_santim') ?? 0) / 100, language)}</strong></span></Panel>
          </div>

          <Panel className="table-panel">
            <div className="panel-heading"><div><p className="eyebrow">SMART REPLENISHMENT</p><h2>Purchase Recommendations</h2></div></div>
            {replenishment.isPending ? <LoadingState label="Computing reorder points…" /> : reorderRows.length ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Product</th><th>Supplier</th><th>On Hand</th><th>Order Qty</th><th>Est. Cost</th><th>Urgency</th></tr></thead>
                  <tbody>
                    {reorderRows.map((item, idx) => {
                      const r = item as Record<string, unknown>
                      const urg = readText(r, 'urgency') ?? 'NORMAL'
                      return (
                        <tr key={readText(r, 'product_id', 'sku') ?? String(idx)}>
                          <td className="table-primary">{readText(r, 'name') ?? '—'}</td>
                          <td>{readText(r, 'supplier_name') ?? 'Unassigned'}</td>
                          <td>{readNumber(r, 'on_hand') ?? 0}</td>
                          <td>{readText(r, 'packaging_suggestion') ?? `${readNumber(r, 'recommended_order_quantity') ?? 0}`}</td>
                          <td>{formatEtb((readNumber(r, 'estimated_cost_santim') ?? 0) / 100, language)}</td>
                          <td><StatusChip tone={urg === 'CRITICAL' ? 'danger' : urg === 'HIGH' ? 'warning' : 'neutral'}>{urg}</StatusChip></td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState title="All SKUs are above reorder point" />}
          </Panel>

          <Panel className="table-panel">
            <div className="panel-heading"><div><p className="eyebrow">FEFO BATCH MONITOR</p><h2>Expiring &amp; Expired Batches</h2></div></div>
            {expiring.isPending ? <LoadingState label="Checking expiry dates…" /> : expiryRows.length ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Product</th><th>Batch</th><th>Expiry Date</th><th>Days Left</th><th>Qty</th><th>At Risk</th><th>Status</th></tr></thead>
                  <tbody>
                    {expiryRows.map((item, idx) => {
                      const r = item as Record<string, unknown>
                      const st = readText(r, 'status') ?? 'UPCOMING'
                      return (
                        <tr key={readText(r, 'batch_id') ?? String(idx)}>
                          <td className="table-primary">{readText(r, 'product_name') ?? '—'}</td>
                          <td>{readText(r, 'batch_number') ?? '—'}</td>
                          <td>{readText(r, 'expiry_date') ?? '—'}</td>
                          <td>{readNumber(r, 'days_remaining') ?? '—'}</td>
                          <td>{readNumber(r, 'remaining_quantity') ?? 0}</td>
                          <td>{formatEtb((readNumber(r, 'at_risk_value_santim') ?? 0) / 100, language)}</td>
                          <td><StatusChip tone={st === 'EXPIRED' || st === 'CRITICAL' ? 'danger' : 'warning'}>{st}</StatusChip></td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState title="No expiring batches within 90 days" />}
          </Panel>
        </div>
      )}

      {tab === 'compliance' && (
        <div className="view-stack">
          <Panel className="backup-panel">
            <div className="panel-heading"><div><p className="eyebrow">NON-FISCAL &amp; CSV EXPORTS</p><h2>Download Accounting Spreadsheets</h2></div></div>
            <p>All CSV downloads apply formula-injection neutralization cleanly. Remember: Daily Close reports and slips are internal commercial controls and do not replace an official Ministry of Revenues (MOR) fiscal machine.</p>
            <div className="backup-actions">
              <Button variant="outline" onClick={exportDailyCsv}><Download data-icon="inline-start" />Daily Shift Summary CSV ({shiftDate})</Button>
              {canSeeCost && <Button variant="outline" onClick={exportProfitCsv} disabled={!prodProfit.length}><Download data-icon="inline-start" />{periodDays}d Product Profitability CSV</Button>}
            </div>
          </Panel>
          <Panel className="settings-note">
            <ShieldAlert />
            <div>
              <strong>MOR Non-Fiscal Commercial Record Disclosure</strong>
              <p>Keep using your Ministry of Revenues cash register for official VAT/TOT fiscal receipts while using Daily Close for cash drawer reconciliation, Telebirr/CBE L2 anti-fraud checks, and customer defter credit.</p>
            </div>
          </Panel>
        </div>
      )}
    </div>
  )
}
