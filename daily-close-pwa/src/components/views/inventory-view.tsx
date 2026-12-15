'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Boxes, PackagePlus, Plus, Search, Truck, Upload } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, Modal, PageIntro, Panel, StatusChip } from '@/components/shared'
import { apiRequest, asArray, asRecord, formatEtb, readNumber, readText } from '@/lib/api'
import { t, type Language } from '@/lib/i18n'

const productSchema = z.object({
  name: z.string().min(1),
  sku: z.string().min(1),
  sellingPrice: z.number().positive(),
  costPrice: z.number().nonnegative(),
  barcode: z.string().optional(),
  openingStock: z.number().int().nonnegative(),
})
const receiveSchema = z.object({
  quantity: z.number().int().positive(),
  unitCost: z.number().nonnegative(),
  supplierId: z.string().optional(),
  paymentStatus: z.enum(['paid_cash', 'paid_transfer', 'supplier_credit']),
  supplierName: z.string().optional(),
  notes: z.string().optional(),
})

type ProductValues = z.infer<typeof productSchema>

export function InventoryView({ language, canSeeCost }: { language: Language; canSeeCost: boolean }) {
  const queryClient = useQueryClient()
  const csvInput = useRef<HTMLInputElement>(null)
  const [search, setSearch] = useState('')
  const [skuFilter, setSkuFilter] = useState<'all' | 'fast' | 'dead' | 'low_margin'>('all')
  const [showProduct, setShowProduct] = useState(false)
  const [receiveProduct, setReceiveProduct] = useState<Record<string, unknown> | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const inventory = useQuery({ queryKey: ['inventory-dashboard'], queryFn: () => apiRequest('/api/v1/inventory/dashboard'), retry: false })
  const productsQuery = useQuery({ queryKey: ['inventory-products'], queryFn: () => apiRequest('/api/v1/inventory/products'), retry: false })
  const skuAnalyticsQuery = useQuery({ queryKey: ['inventory-sku-analytics'], queryFn: () => apiRequest('/api/v1/inventory/sku-analytics?days=30'), enabled: canSeeCost, retry: false })
  const warehousesQuery = useQuery({ queryKey: ['inventory-warehouses'], queryFn: () => apiRequest('/api/v1/inventory/warehouses'), retry: false })
  const suppliersQuery = useQuery({ queryKey: ['inventory-suppliers'], queryFn: () => apiRequest('/api/v1/inventory/suppliers'), enabled: canSeeCost, retry: false })

  const warehouses = asArray(warehousesQuery.data, 'warehouses')
  const suppliersList = asArray(suppliersQuery.data, 'suppliers')
  const primaryWarehouse = warehouses.find((entry) => Boolean((entry as Record<string, unknown>)?.is_primary)) ?? warehouses[0]
  const warehouseId = readText((primaryWarehouse && typeof primaryWarehouse === 'object' ? primaryWarehouse : {}) as Record<string, unknown>, 'id', 'warehouse_id', 'warehouseId')
  const products = asArray(productsQuery.data, 'products', 'items')
  const skuAnalyticsMap = useMemo(() => {
    const map = new Map<string, Record<string, unknown>>()
    for (const entry of asArray(skuAnalyticsQuery.data, 'skus')) {
      const r = asRecord(entry)
      const pid = readText(r, 'product_id', 'id')
      if (pid) map.set(pid, r)
    }
    return map
  }, [skuAnalyticsQuery.data])
  const skuSummary = asRecord(asRecord(skuAnalyticsQuery.data).summary)

  const filtered = useMemo(() => products.filter((item) => {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
    const term = search.trim().toLowerCase()
    const matchesText = !term || [readText(row, 'name'), readText(row, 'sku'), readText(row, 'barcode')].some((value) => value?.toLowerCase().includes(term))
    if (!matchesText) return false
    const pid = readText(row, 'id', 'productId') ?? ''
    const analytics = skuAnalyticsMap.get(pid)
    const isDead = Boolean(analytics?.is_dead_stock ?? row.is_dead_stock)
    const velocity = readNumber(analytics ?? row, 'daily_velocity') ?? 0
    const marginPct = readNumber(analytics ?? row, 'gross_margin_percentage', 'realized_margin_percentage_30d') ?? 0
    if (skuFilter === 'dead') return isDead
    if (skuFilter === 'fast') return velocity > 0
    if (skuFilter === 'low_margin') return marginPct < 10
    return true
  }), [products, search, skuAnalyticsMap, skuFilter])

  const invalidateInventory = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['inventory-dashboard'] }),
      queryClient.invalidateQueries({ queryKey: ['inventory-products'] }),
      queryClient.invalidateQueries({ queryKey: ['inventory-sku-analytics'] }),
      queryClient.invalidateQueries({ queryKey: ['pos-catalog'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard-today'] }),
    ])
  }

  const addProduct = useMutation({
    mutationFn: (values: ProductValues) => apiRequest('/api/v1/inventory/products', {
      method: 'POST',
      body: JSON.stringify({
        name: values.name.trim(),
        sku: values.sku.trim(),
        selling_price_santim: Math.round(values.sellingPrice * 100),
        cost_price_santim: Math.round(values.costPrice * 100),
        ...(values.barcode?.trim() ? { barcode: values.barcode.trim() } : {}),
        initial_stock: values.openingStock,
      }),
    }),
    onSuccess: async () => {
      await invalidateInventory()
      setShowProduct(false)
      setNotice('Product saved cleanly.')
    },
  })

  const receiveStock = useMutation({
    mutationFn: (values: { productId: string; warehouseId: string | null; quantity: number; unitCost: number; supplierId?: string; paymentStatus: 'paid_cash' | 'paid_transfer' | 'supplier_credit'; supplierName?: string; notes?: string }) => {
      const noteParts = [values.supplierName?.trim() ? `Supplier: ${values.supplierName.trim()}` : '', values.notes?.trim() ?? ''].filter(Boolean)
      return apiRequest('/api/v1/inventory/receive-batch', {
        method: 'POST',
        body: JSON.stringify({
          idempotencyKey: `recv-${crypto.randomUUID()}`,
          ...(values.warehouseId ? { warehouseId: values.warehouseId } : {}),
          ...(values.supplierId ? { supplierId: values.supplierId } : {}),
          paymentStatus: values.paymentStatus,
          ...(noteParts.length ? { notes: noteParts.join(' · ') } : {}),
          items: [{
            productId: values.productId,
            quantity: values.quantity,
            unitCostSantim: Math.round(values.unitCost * 100),
          }],
        }),
      })
    },
    onSuccess: async () => {
      await Promise.all([invalidateInventory(), queryClient.invalidateQueries({ queryKey: ['inventory-suppliers'] })])
      setReceiveProduct(null)
      setNotice('Stock batch received into warehouse.')
    },
  })

  const seed = useMutation({
    mutationFn: () => apiRequest('/api/v1/inventory/seed-starter-pack', { method: 'POST', body: JSON.stringify({}) }),
    onSuccess: async (res) => {
      await invalidateInventory()
      const rec = asRecord(res)
      const count = readNumber(rec, 'products_created')
      setNotice(rec.already_populated ? 'Starter pack already populated.' : `Sample Shop Pack loaded (${count ?? 5} products).`)
    },
  })

  const csvImport = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData()
      formData.append('file', file)
      return apiRequest('/api/v1/inventory/import/products', { method: 'POST', body: formData })
    },
    onSuccess: async (res) => {
      await invalidateInventory()
      const rec = asRecord(res)
      const count = readNumber(rec, 'imported_count', 'imported')
      setNotice(`CSV import finished (${count ?? 0} products imported).`)
    },
    onError: (err) => setNotice(err instanceof Error ? err.message : 'CSV import failed.'),
  })

  if (!inventory.data && !productsQuery.data && (inventory.isPending || productsQuery.isPending)) {
    return <LoadingState label="Loading inventory from your shop…" />
  }
  if (!productsQuery.data && productsQuery.isError) {
    return <><PageIntro title={t('inventory', language)} /><ErrorState error={productsQuery.error} onRetry={() => { void inventory.refetch(); void productsQuery.refetch() }} /></>
  }

  return (
    <div className="view-stack">
      <PageIntro
        title={t('inventory', language)}
        description="Know what is on your shelves and what needs attention."
        action={canSeeCost ? (
          <div className="row-actions">
            <Button variant="outline" onClick={() => csvInput.current?.click()} disabled={csvImport.isPending}>
              <Upload data-icon="inline-start" />
              {csvImport.isPending ? 'Importing…' : 'CSV import'}
            </Button>
            <input
              ref={csvInput}
              type="file"
              accept=".csv,text/csv"
              className="visually-hidden"
              aria-label="Import products CSV"
              onChange={(event) => {
                const file = event.target.files?.[0]
                if (file) csvImport.mutate(file)
                event.target.value = ''
              }}
            />
            <Button onClick={() => setShowProduct(true)}>
              <Plus data-icon="inline-start" />
              {t('addProduct', language)}
            </Button>
          </div>
        ) : undefined}
      />

      {notice && <div className="inline-alert" role="status">{notice}<button onClick={() => setNotice(null)} aria-label="Dismiss message">×</button></div>}
      {inventory.isError && <div className="inline-alert" role="status">Inventory summary is unavailable; showing live catalog products.</div>}

      <div className="inventory-toolbar">
        <label className="search-control">
          <Search aria-hidden="true" />
          <input aria-label={t('searchInventory', language)} placeholder={t('searchInventory', language)} value={search} onChange={(event) => setSearch(event.target.value)} />
        </label>
        {canSeeCost && (
          <div className="tab-strip" role="group" aria-label="SKU analytics filter">
            <button type="button" className={`tab-pill${skuFilter === 'all' ? ' is-active' : ''}`} onClick={() => setSkuFilter('all')}>All ({products.length})</button>
            <button type="button" className={`tab-pill${skuFilter === 'fast' ? ' is-active' : ''}`} onClick={() => setSkuFilter('fast')}>Fast Moving</button>
            <button type="button" className={`tab-pill${skuFilter === 'dead' ? ' is-active' : ''}`} onClick={() => setSkuFilter('dead')}>Dead Stock ({readNumber(skuSummary, 'dead_stock_count') ?? 0})</button>
            <button type="button" className={`tab-pill${skuFilter === 'low_margin' ? ' is-active' : ''}`} onClick={() => setSkuFilter('low_margin')}>Margin &lt; 10%</button>
          </div>
        )}
        <span className="muted-count">{filtered.length} SKUs</span>
      </div>

      {canSeeCost && skuAnalyticsQuery.data != null && (
        <div className="repayment-balance" style={{ marginBottom: 10 }}>
          <span>30d Gross Profit: <strong>{formatEtb((readNumber(skuSummary, 'total_gross_profit_santim') ?? 0) / 100, language)}</strong></span>
          <span>Dead Stock SKUs: <strong>{readNumber(skuSummary, 'dead_stock_count') ?? 0}</strong></span>
          <span>Trapped Capital: <strong>{formatEtb((readNumber(skuSummary, 'total_trapped_capital_santim') ?? 0) / 100, language)}</strong></span>
        </div>
      )}

      <Panel className="table-panel">
        {filtered.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>{t('product', language)}</th>
                  <th>{t('sku', language)}</th>
                  <th>UOM</th>
                  <th>{t('stock', language)}</th>
                  <th>{t('price', language)}</th>
                  {canSeeCost && <th>{t('cost', language)}</th>}
                  {canSeeCost && <th>30d Sold</th>}
                  {canSeeCost && <th>30d Profit</th>}
                  {canSeeCost && <th>Margin %</th>}
                  {canSeeCost && <th>Velocity</th>}
                  {canSeeCost && <th aria-label="Actions" />}
                </tr>
              </thead>
              <tbody>
                {filtered.map((item, index) => {
                  const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                  const pid = readText(row, 'id', 'productId') ?? ''
                  const analytics = skuAnalyticsMap.get(pid)
                  const sellingSantim = readNumber(row, 'selling_price_santim', 'sellingPriceSantim')
                  const selling = sellingSantim != null ? sellingSantim / 100 : readNumber(row, 'sellingPriceEtb', 'sellingPrice')
                  const costSantim = readNumber(row, 'cost_price_santim', 'costPriceSantim')
                  const cost = costSantim != null ? costSantim / 100 : readNumber(row, 'costPriceEtb', 'costPrice')
                  const quantity = readNumber(row, 'total_on_hand', 'quantity', 'onHand', 'stockOnHand', 'stock')
                  const minLevel = readNumber(row, 'min_stock_level', 'reorderLevel', 'lowStockThreshold') ?? 0
                  const isLow = quantity != null && minLevel > 0 && quantity <= minLevel
                  const unitsSold = readNumber(analytics ?? row, 'units_sold', 'units_sold_30d') ?? 0
                  const grossProfitSantim = readNumber(analytics ?? row, 'gross_profit_santim', 'gross_profit_santim_30d') ?? 0
                  const marginPct = readNumber(analytics ?? row, 'gross_margin_percentage', 'realized_margin_percentage_30d') ?? 0
                  const dailyVelocity = readNumber(analytics ?? row, 'daily_velocity') ?? 0
                  const velStatus = readText(analytics ?? row, 'velocity_status') ?? (quantity === 0 ? 'OUT_OF_STOCK' : 'HEALTHY')
                  const isDead = Boolean(analytics?.is_dead_stock ?? row.is_dead_stock)
                  const statusTone = velStatus === 'OUT_OF_STOCK' || velStatus === 'CRITICAL_LOW' ? 'danger' : isDead || velStatus === 'LOW_STOCK' || velStatus === 'DEAD_STOCK' ? 'warning' : 'good'
                  return (
                    <tr key={pid || String(index)}>
                      <td>
                        <div className="product-cell">
                          <span className="product-avatar"><Boxes /></span>
                          <span>
                            <strong>{readText(row, 'name', 'productName') ?? '—'}</strong>
                            <small>{readText(row, 'barcode') ?? 'No barcode'}</small>
                          </span>
                        </div>
                      </td>
                      <td>{readText(row, 'sku') ?? '—'}</td>
                      <td>{readText(row, 'base_uom', 'baseUom') ?? 'pcs'}</td>
                      <td><StatusChip tone={isLow ? 'warning' : 'neutral'}>{quantity ?? '—'}</StatusChip></td>
                      <td className="table-primary">{formatEtb(selling, language)}</td>
                      {canSeeCost && <td>{formatEtb(cost, language)}</td>}
                      {canSeeCost && <td>{unitsSold} <small>({dailyVelocity}/d)</small></td>}
                      {canSeeCost && <td className="table-primary">{formatEtb(grossProfitSantim / 100, language)}</td>}
                      {canSeeCost && <td><StatusChip tone={marginPct < 5 ? 'danger' : marginPct >= 20 ? 'good' : 'warning'}>{marginPct}%</StatusChip></td>}
                      {canSeeCost && <td><StatusChip tone={statusTone}>{velStatus.replaceAll('_', ' ')}</StatusChip></td>}
                      {canSeeCost && (
                        <td>
                          <Button variant="outline" size="sm" onClick={() => setReceiveProduct(row)}>
                            <Truck data-icon="inline-start" />{t('receiveStock', language)}
                          </Button>
                        </td>
                      )}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : products.length ? (
          <EmptyState title={t('noResults', language)} />
        ) : (
          <EmptyState
            title={t('emptyInventory', language)}
            description="Add products manually, import CSV, or load 5 sample Ethiopian retail SKUs in one tap."
            action={canSeeCost ? (
              <Button variant="outline" onClick={() => seed.mutate()} disabled={seed.isPending}>
                {seed.isPending ? 'Loading…' : `${t('loadSample', language)} / የሙከራ ዕቃዎችን ጫን`}
              </Button>
            ) : undefined}
          />
        )}
      </Panel>
      {seed.isError && <p className="form-error" role="alert">{seed.error.message}</p>}
      <p className="fine-print">Inventory values are supplied by your shop&apos;s existing backend. Product prices are sent as integer santim.</p>

      {showProduct && <ProductModal language={language} isSaving={addProduct.isPending} error={addProduct.error} onClose={() => setShowProduct(false)} onSave={(values) => addProduct.mutate(values)} />}
      {receiveProduct && (
        <ReceiveModal
          language={language}
          product={receiveProduct}
          warehouseId={warehouseId}
          suppliers={suppliersList}
          isSaving={receiveStock.isPending}
          error={receiveStock.error}
          onClose={() => setReceiveProduct(null)}
          onSave={(values) => {
            const productId = readText(receiveProduct, 'id', 'productId')
            if (productId) receiveStock.mutate({ productId, warehouseId, ...values })
          }}
        />
      )}
    </div>
  )
}

function ProductModal({ language, isSaving, error, onClose, onSave }: {
  language: Language; isSaving: boolean; error: unknown; onClose: () => void; onSave: (values: ProductValues) => void
}) {
  const form = useForm<ProductValues>({ resolver: zodResolver(productSchema), defaultValues: { name: '', sku: '', sellingPrice: 0, costPrice: 0, barcode: '', openingStock: 0 } })
  return (
    <Modal title={t('addProduct', language)} onClose={onClose}>
      <form className="form-stack" onSubmit={form.handleSubmit(onSave)}>
        <label className="form-field"><span>{t('product', language)}</span><input {...form.register('name')} autoFocus />{form.formState.errors.name && <small>Enter a product name.</small>}</label>
        <label className="form-field"><span>{t('sku', language)}</span><input {...form.register('sku')} />{form.formState.errors.sku && <small>Enter a SKU.</small>}</label>
        <label className="form-field"><span>{t('barcode', language)}</span><input {...form.register('barcode')} inputMode="numeric" /></label>
        <div className="form-row">
          <label className="form-field"><span>{t('price', language)} (ETB)</span><input type="number" min="0.01" step="0.01" {...form.register('sellingPrice', { valueAsNumber: true })} />{form.formState.errors.sellingPrice && <small>Enter a price above zero.</small>}</label>
          <label className="form-field"><span>{t('cost', language)} (ETB)</span><input type="number" min="0" step="0.01" {...form.register('costPrice', { valueAsNumber: true })} />{form.formState.errors.costPrice && <small>Enter a valid cost.</small>}</label>
        </div>
        <label className="form-field"><span>{t('initialStock', language)}</span><input type="number" min="0" step="1" {...form.register('openingStock', { valueAsNumber: true })} /></label>
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button variant="outline" type="button" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}>{isSaving ? 'Saving…' : t('saveProduct', language)}</Button></div>
      </form>
    </Modal>
  )
}

function ReceiveModal({ language, product, warehouseId, suppliers, isSaving, error, onClose, onSave }: {
  language: Language; product: Record<string, unknown>; warehouseId: string | null; suppliers: unknown[]; isSaving: boolean; error: unknown; onClose: () => void; onSave: (values: { quantity: number; unitCost: number; supplierId?: string; paymentStatus: 'paid_cash' | 'paid_transfer' | 'supplier_credit'; supplierName?: string; notes?: string }) => void
}) {
  const defaultCost = (readNumber(product, 'cost_price_santim', 'costPriceSantim') ?? 0) / 100
  const form = useForm<{ quantity: number; unitCost: number; supplierId?: string; paymentStatus: 'paid_cash' | 'paid_transfer' | 'supplier_credit'; supplierName?: string; notes?: string }>({
    resolver: zodResolver(receiveSchema),
    defaultValues: { quantity: 1, unitCost: defaultCost, supplierId: '', paymentStatus: 'paid_cash', supplierName: '', notes: '' },
  })
  return (
    <Modal title={`${t('receiveStock', language)} · ${readText(product, 'name', 'productName') ?? 'Product'}`} onClose={onClose}>
      <form className="form-stack" onSubmit={form.handleSubmit(onSave)}>
        <div className="form-row">
          <label className="form-field"><span>Quantity received</span><input type="number" min="1" step="1" {...form.register('quantity', { valueAsNumber: true })} /></label>
          <label className="form-field"><span>Unit cost (ETB)</span><input type="number" min="0" step="0.01" {...form.register('unitCost', { valueAsNumber: true })} /></label>
        </div>
        <div className="form-row">
          <label className="form-field">
            <span>Supplier (optional)</span>
            <select {...form.register('supplierId')}>
              <option value="">No supplier selected</option>
              {suppliers.map((item, idx) => {
                const s = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                const id = readText(s, 'id') ?? ''
                return id ? <option key={id || idx} value={id}>{readText(s, 'name') ?? 'Supplier'}</option> : null
              })}
            </select>
          </label>
          <label className="form-field">
            <span>Payment status</span>
            <select {...form.register('paymentStatus')}>
              <option value="paid_cash">Paid Cash</option>
              <option value="paid_transfer">Paid Transfer</option>
              <option value="supplier_credit">On Supplier Credit (To Pay)</option>
            </select>
          </label>
        </div>
        <label className="form-field"><span>Supplier reference (optional)</span><input {...form.register('supplierName')} /></label>
        <label className="form-field"><span>Notes (optional)</span><textarea rows={2} {...form.register('notes')} /></label>
        {!warehouseId && <p className="form-hint">Using your shop&apos;s primary warehouse on the server.</p>}
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}><PackagePlus data-icon="inline-start" />{isSaving ? 'Saving…' : 'Receive stock'}</Button></div>
      </form>
    </Modal>
  )
}
