'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Barcode, Camera, Check, CircleDollarSign, MessageSquareText, Minus, Plus, Search, ShoppingBag, Wallet } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { EmptyState, LoadingState, Modal, PageIntro, Panel, ScannerPanel, StatusChip, useOnline } from '@/components/shared'
import { ApiError, apiRequest, asArray, asRecord, formatEtb, readNumber, readText } from '@/lib/api'
import { checkLocalDuplicateReference, enqueueOperation, readCatalog, recordUsedDigitalReferences, saveCatalog, updateOutbox, type PendingReceiptVerification } from '@/lib/offline/database'
import { parseDigitalReceipt } from '@/lib/offline/receipt-parser'
import { formatBilingualDate } from '@/calendar'
import { t, type Language } from '@/lib/i18n'

const tenderMethods = [
  { id: 'cash', label: 'Cash' },
  { id: 'telebirr', label: 'Telebirr' },
  { id: 'cbe_birr', label: 'CBE Birr' },
  { id: 'boa', label: 'BOA' },
  { id: 'credit', label: 'Customer credit' },
] as const

const SAMPLE_SMS_SALE_127 = 'Dear Customer, you have received ETB 850.00 from Tigist Alemu (0911456789). Transaction ID: BTL99887766.'
const SAMPLE_SMS_SALE_CBE = 'Your account 1000123456789 has been Credited with ETB 2,400.00 Ref: FT26333ABCD9.'

type TenderMethod = (typeof tenderMethods)[number]['id']
type CatalogProduct = { id: string; name: string; sku: string; barcode: string; category: string; price: number | null; quantity: number | null; minStock: number; source: Record<string, unknown> }
type Receipt = { reference: string; total: number; items: Array<{ name: string; quantity: number; price: number }>; status: 'confirmed' | 'pending'; createdAt: Date }

function toProducts(value: unknown): CatalogProduct[] {
  return asArray(value, 'products', 'items', 'catalog').flatMap((entry) => {
    if (!entry || typeof entry !== 'object') return []
    const row = entry as Record<string, unknown>
    const id = readText(row, 'id', 'productId', 'product_id')
    const name = readText(row, 'name', 'productName', 'product_name')
    if (!id || !name) return []
    const santim = readNumber(row, 'retailPriceSantim', 'sellingPriceSantim', 'selling_price_santim', 'priceSantim')
    const etb = readNumber(row, 'retailPriceEtb', 'sellingPriceEtb', 'selling_price_etb', 'sellingPrice')
    return [{
      id,
      name,
      sku: readText(row, 'sku', 'productCode') ?? '',
      barcode: readText(row, 'barcode', 'barcodeValue') ?? '',
      category: readText(row, 'category', 'categoryName') ?? '',
      price: santim != null ? santim / 100 : etb,
      quantity: readNumber(row, 'quantityOnHand', 'total_on_hand', 'quantity', 'onHand', 'stock'),
      minStock: readNumber(row, 'minStockLevel', 'min_stock_level') ?? 0,
      source: row,
    }]
  })
}

export function PosView({ language, globalSearch, shopName, canManageInventory, onNavigate }: {
  language: Language
  globalSearch: string
  shopName: string
  canManageInventory: boolean
  onNavigate?: (view: string) => void
}) {
  const online = useOnline()
  const queryClient = useQueryClient()
  const [localSearch, setLocalSearch] = useState('')
  const [stockFilter, setStockFilter] = useState<'all' | 'instock' | 'low'>('all')
  const [quickAddOpen, setQuickAddOpen] = useState(false)
  const [cart, setCart] = useState<Record<string, { product: CatalogProduct; quantity: number }>>({})
  const [method, setMethod] = useState<TenderMethod>('cash')
  const [splitTender, setSplitTender] = useState(false)
  const [amounts, setAmounts] = useState<Record<TenderMethod, string>>({ cash: '0', telebirr: '0', cbe_birr: '0', boa: '0', credit: '0' })
  const [retailerId, setRetailerId] = useState('')
  const [receiptText, setReceiptText] = useState<Record<string, string>>({ telebirr: '', cbe_birr: '', boa: '' })
  const [verifiedReceipts, setVerifiedReceipts] = useState<Record<string, string>>({})
  const [localDuplicateError, setLocalDuplicateError] = useState<string | null>(null)
  const [verificationMessage, setVerificationMessage] = useState<string | null>(null)
  const [smsText, setSmsText] = useState('')
  const [scannerTarget, setScannerTarget] = useState<null | { kind: 'product' } | { kind: 'receipt'; method: 'telebirr' | 'cbe_birr' | 'boa' }>(null)
  const [lastReceipt, setLastReceipt] = useState<Receipt | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const checkoutLock = useRef(false)

  const catalog = useQuery({
    queryKey: ['pos-catalog'],
    queryFn: async () => {
      try {
        const result = await apiRequest('/api/v1/pos/catalog-sync')
        const source = asRecord(result)
        const sourceWarehouse = asRecord(source.warehouse)
        const safeCatalog = {
          warehouseId: readText(source, 'warehouseId', 'warehouse_id', 'defaultWarehouseId') ?? readText(sourceWarehouse, 'id', 'warehouseId', 'warehouse_id'),
          customers: asArray(result, 'customers'),
          products: toProducts(result).map(({ id, name, sku, barcode, category, price, quantity }) => ({
            id,
            name,
            sku,
            barcode,
            category,
            retailPriceEtb: price,
            quantityOnHand: quantity,
          })),
        }
        await saveCatalog(safeCatalog)
        return safeCatalog
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 0) && online) throw error
        const cached = await readCatalog()
        if (cached) return cached
        throw error
      }
    },
    retry: false,
  })

  const warehousesQuery = useQuery({
    queryKey: ['inventory-warehouses'],
    queryFn: () => apiRequest('/api/v1/inventory/warehouses'),
    enabled: online,
    retry: false,
  })

  const smsPreview = useMutation({
    mutationFn: () => apiRequest('/api/v1/pos/sms-sale-preview', { method: 'POST', body: JSON.stringify({ smsText: smsText.trim() }) }),
  })

  const quickCreate = useMutation({
    mutationFn: (values: { name: string; sku: string; sellingPrice: number; costPrice: number; openingStock: number; barcode?: string }) => apiRequest('/api/v1/inventory/products', {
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
      setQuickAddOpen(false)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['pos-catalog'] }),
        queryClient.invalidateQueries({ queryKey: ['inventory-products'] }),
        queryClient.invalidateQueries({ queryKey: ['inventory-dashboard'] }),
      ])
    },
  })

  const products = useMemo(() => toProducts(catalog.data), [catalog.data])
  const catalogWarehouseId = readText(asRecord(catalog.data), 'warehouseId', 'defaultWarehouseId')
  const warehouses = asArray(warehousesQuery.data, 'warehouses')
  const primaryWarehouse = warehouses.find((entry) => Boolean((entry as Record<string, unknown>)?.is_primary)) ?? warehouses[0]
  const resolvedWarehouseId = catalogWarehouseId ?? readText((primaryWarehouse && typeof primaryWarehouse === 'object' ? primaryWarehouse : {}) as Record<string, unknown>, 'id', 'warehouse_id', 'warehouseId') ?? ''

  const search = localSearch || globalSearch
  const matchedProducts = useMemo(() => products.filter((product) => {
    const needle = search.trim().toLowerCase()
    const matchesText = !needle || [product.name, product.sku, product.barcode, product.category].some((value) => value.toLowerCase().includes(needle))
    if (!matchesText) return false
    if (stockFilter === 'instock') return (product.quantity ?? 0) > 0
    if (stockFilter === 'low') return product.quantity != null && product.quantity <= Math.max(1, product.minStock)
    return true
  }), [products, search, stockFilter])

  const cartLines = Object.values(cart)
  const total = cartLines.reduce((sum, line) => sum + (line.product.price ?? 0) * line.quantity, 0)
  const isCredit = splitTender ? Number(amounts.credit) > 0 : method === 'credit'

  const retailerQuery = useQuery({
    queryKey: ['retailers-for-checkout'],
    queryFn: () => apiRequest('/api/v1/shops/overdue'),
    enabled: isCredit && online,
    retry: false,
  })

  const retailers = useMemo(() => {
    const live = asArray(retailerQuery.data, 'retailers', 'customers', 'items')
    if (live.length) return live
    return asArray(catalog.data, 'customers')
  }, [catalog.data, retailerQuery.data])

  const tenders = splitTender
    ? tenderMethods.map(({ id }) => ({ paymentMethod: id, amount: Number(amounts[id] || 0) })).filter((item) => item.amount > 0)
    : total > 0 ? [{ paymentMethod: method, amount: total }] : []
  const tenderTotal = tenders.reduce((sum, item) => sum + item.amount, 0)
  const tenderMatches = Math.round(tenderTotal * 100) === Math.round(total * 100)
  const digitalMethods = tenders.filter((item) => item.paymentMethod === 'telebirr' || item.paymentMethod === 'cbe_birr' || item.paymentMethod === 'boa')
  const digitalVerified = digitalMethods.every((item) => {
    const raw = receiptText[item.paymentMethod]?.trim() ?? ''
    if (!raw) return false
    if (online) return verifiedReceipts[item.paymentMethod] === raw
    return parseDigitalReceipt(raw, item.paymentMethod as 'telebirr' | 'cbe_birr' | 'boa') !== null
  })

  useEffect(() => {
    if (!splitTender && total > 0) setAmounts((current) => ({ ...current, [method]: total.toFixed(2) }))
  }, [method, splitTender, total])

  const checkout = useMutation({
    mutationFn: async (variables: {
      payload: Record<string, unknown>
      offlinePayload: Record<string, unknown>
      pendingVerifications: PendingReceiptVerification[]
      receipt: Omit<Receipt, 'reference' | 'status' | 'createdAt'>
      idempotencyKey: string
    }) => {
      try {
        const response = await apiRequest('/api/v1/pos/checkout', { method: 'POST', body: JSON.stringify(variables.payload) })
        const paymentLines = asArray(asRecord(response), 'paymentLines')
        const refsToRecord = variables.pendingVerifications.map((pv) => {
          const lineMatch = paymentLines.find((entry) => readText(asRecord(entry), 'reference')?.toUpperCase() === pv.reference.toUpperCase())
          return {
            reference: pv.reference,
            provider: pv.paymentMethod,
            amountSantim: Math.round(pv.expectedAmountEtb * 100),
            operationId: variables.idempotencyKey,
            status: 'verified' as const,
            paymentLineId: lineMatch ? readText(asRecord(lineMatch), 'paymentLineId') ?? undefined : undefined,
          }
        })
        if (refsToRecord.length) await recordUsedDigitalReferences(refsToRecord)
        return { status: 'confirmed' as const, response, variables }
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 0) && online) throw error
        const saved = await enqueueOperation({
          kind: 'checkout',
          idempotencyKey: variables.idempotencyKey,
          payload: variables.offlinePayload,
          ...(variables.pendingVerifications.length ? { pendingVerifications: variables.pendingVerifications } : {}),
        })
        if (variables.pendingVerifications.length) {
          const updatedOp = { ...saved, status: 'pending' as const, pendingVerifications: variables.pendingVerifications }
          await updateOutbox(updatedOp)
          await recordUsedDigitalReferences(
            variables.pendingVerifications.map((pv) => ({
              reference: pv.reference,
              provider: pv.paymentMethod,
              amountSantim: Math.round(pv.expectedAmountEtb * 100),
              operationId: saved.id,
              status: 'pending_verification' as const,
            })),
          )
        }
        return { status: 'pending' as const, response: saved, variables }
      }
    },
    onSuccess: async (result) => {
      const response = asRecord(result.response)
      const reference = readText(response, 'invoiceNumber', 'invoiceId', 'reference', 'id') ?? (result.status === 'pending' ? `LOCAL-${result.variables.idempotencyKey.slice(-8)}` : 'Confirmed')
      setLastReceipt({ ...result.variables.receipt, reference, status: result.status, createdAt: new Date() })
      setCart({})
      setAmounts({ cash: '0', telebirr: '0', cbe_birr: '0', boa: '0', credit: '0' })
      setRetailerId('')
      setReceiptText({ telebirr: '', cbe_birr: '', boa: '' })
      setVerifiedReceipts({})
      setLocalDuplicateError(null)
      setActionError(null)
      if (result.status === 'confirmed') {
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['dashboard-today'] }),
          queryClient.invalidateQueries({ queryKey: ['inventory-dashboard'] }),
          queryClient.invalidateQueries({ queryKey: ['inventory-products'] }),
          queryClient.invalidateQueries({ queryKey: ['inventory-sku-analytics'] }),
          queryClient.invalidateQueries({ queryKey: ['pos-catalog'] }),
        ])
      }
      await queryClient.invalidateQueries({ queryKey: ['offline-outbox'] })
      checkoutLock.current = false
    },
    onError: (error) => { checkoutLock.current = false; setActionError(error instanceof Error ? error.message : 'Checkout failed.') },
  })

  const verifyDigital = useMutation({
    mutationFn: async ({ selectedMethod, text }: { selectedMethod: string; text: string }) => {
      const dup = await checkLocalDuplicateReference(text)
      if (dup) {
        throw new ApiError(`Duplicate receipt reference '${dup.reference}' already used on this device — DO NOT RELEASE GOODS.`, 409)
      }
      return apiRequest('/api/v1/payments/verify-digital', {
        method: 'POST',
        body: JSON.stringify({ receiptTextOrReference: text.trim(), expectedAmountEtb: Number(amounts[selectedMethod as TenderMethod] || total) }),
      })
    },
    onSuccess: (result, variables) => {
      const response = asRecord(result)
      const level = readText(response, 'evidenceLevel', 'verificationLevel', 'level', 'status')?.toUpperCase()
      setLocalDuplicateError(null)
      if (level === 'L2') {
        setVerifiedReceipts((current) => ({ ...current, [variables.selectedMethod]: variables.text.trim() }))
        setVerificationMessage('L2 receipt confirmed by your payment-verification service.')
      } else if (level === 'L4' || level === 'PENDING') {
        setVerificationMessage('Receipt is pending review. It will not be counted as verified yet.')
      } else {
        setVerificationMessage(`Receipt status: ${level ?? 'unconfirmed'}. Checkout remains blocked until L2 verification.`)
      }
    },
    onError: (error) => setVerificationMessage(error instanceof ApiError && error.status === 409 ? error.message : error instanceof Error ? error.message : 'Verification failed.'),
  })
  const duplicateReceipt = Boolean(localDuplicateError) || (verifyDigital.error instanceof ApiError && verifyDigital.error.status === 409) || readText(asRecord(verifyDigital.data), 'evidenceLevel', 'verificationLevel', 'level', 'status')?.toUpperCase() === 'DUPLICATE'

  const addProduct = (product: CatalogProduct) => {
    if (product.price == null || product.price <= 0) {
      setActionError(`${product.name} has no valid selling price in the server catalog.`)
      return
    }
    setCart((current) => ({ ...current, [product.id]: { product, quantity: (current[product.id]?.quantity ?? 0) + 1 } }))
    setActionError(null)
  }
  const changeQuantity = (id: string, delta: number) => setCart((current) => {
    const line = current[id]
    if (!line) return current
    const quantity = line.quantity + delta
    if (quantity <= 0) {
      const next = { ...current }
      delete next[id]
      return next
    }
    return { ...current, [id]: { ...line, quantity } }
  })
  const handleReceiptInputChange = useCallback(async (targetMethod: string, value: string) => {
    setReceiptText((current) => ({ ...current, [targetMethod]: value }))
    setVerifiedReceipts((current) => ({ ...current, [targetMethod]: '' }))
    setLocalDuplicateError(null)
    if (!value.trim()) {
      setVerificationMessage(null)
      return
    }
    const parsed = parseDigitalReceipt(value, targetMethod as 'telebirr' | 'cbe_birr' | 'boa')
    const dup = await checkLocalDuplicateReference(value)
    if (dup) {
      const msg = `Duplicate receipt reference '${dup.reference}' already used on this device — DO NOT RELEASE GOODS.`
      setLocalDuplicateError(msg)
      setVerificationMessage(msg)
      return
    }
    if (!online && parsed) {
      setVerificationMessage(`Offline queue ready (${parsed.provider.toUpperCase()} · Ref ${parsed.reference}). Will verify on reconnect.`)
    } else {
      setVerificationMessage(null)
    }
  }, [online])

  const scanResult = useCallback((value: string) => {
    if (scannerTarget?.kind === 'receipt') {
      void handleReceiptInputChange(scannerTarget.method, value)
      setActionError(null)
      return
    }
    const exactMatch = products.find((p) => p.barcode === value.trim() || p.sku.toLowerCase() === value.trim().toLowerCase())
    if (exactMatch && exactMatch.price != null && exactMatch.price > 0) {
      setCart((current) => ({ ...current, [exactMatch.id]: { product: exactMatch, quantity: (current[exactMatch.id]?.quantity ?? 0) + 1 } }))
      setActionError(null)
      return
    }
    setLocalSearch(value)
    setActionError(null)
  }, [handleReceiptInputChange, products, scannerTarget])
  const closeScanner = useCallback(() => setScannerTarget(null), [])

  const submitCheckout = async () => {
    if (checkoutLock.current) return
    setActionError(null)
    if (!cartLines.length) return setActionError('Add a product to the sale first.')
    const exactTotal = Math.round(total * 100) / 100
    if (Math.round(tenderTotal * 100) !== Math.round(exactTotal * 100)) return setActionError('Tender amounts must exactly match the estimated cart total.')
    if (isCredit && !retailerId) return setActionError('Select a customer before adding a credit tender.')

    // Parse & block local duplicate references immediately (online or offline)
    const pendingVerifications: PendingReceiptVerification[] = []
    const seenInCart = new Set<string>()
    for (const dm of digitalMethods) {
      const raw = receiptText[dm.paymentMethod]?.trim() ?? ''
      if (!raw) return setActionError(`Scan or paste the ${dm.paymentMethod.toUpperCase()} receipt reference first.`)
      const parsed = parseDigitalReceipt(raw, dm.paymentMethod as 'telebirr' | 'cbe_birr' | 'boa')
      if (!parsed) return setActionError(`Could not extract a valid transaction reference from ${dm.paymentMethod.toUpperCase()} input.`)
      if (seenInCart.has(parsed.reference)) {
        return setActionError(`Reference '${parsed.reference}' cannot be used twice in the same checkout.`)
      }
      seenInCart.add(parsed.reference)
      const dup = await checkLocalDuplicateReference(raw)
      if (dup) {
        const msg = `Duplicate receipt reference '${dup.reference}' already used on this device — DO NOT RELEASE GOODS.`
        setLocalDuplicateError(msg)
        setVerificationMessage(msg)
        return setActionError(msg)
      }
      if (online && verifiedReceipts[dm.paymentMethod] !== raw) {
        return setActionError('Verify each digital receipt at L2 before completing online checkout.')
      }
      pendingVerifications.push({
        paymentMethod: dm.paymentMethod,
        reference: parsed.reference,
        rawText: raw,
        expectedAmountEtb: dm.amount,
        status: online ? 'verified' : 'pending_verification',
      })
    }

    checkoutLock.current = true
    const idempotencyKey = `dc-${crypto.randomUUID()}`
    const basePayload = {
      idempotencyKey,
      ...(resolvedWarehouseId ? { warehouseId: resolvedWarehouseId } : {}),
      items: cartLines.map(({ product, quantity }) => ({ productId: product.id, quantity })),
      ...(retailerId ? { shopId: retailerId } : {}),
    }
    const payload: Record<string, unknown> = {
      ...basePayload,
      tenders: tenders.map((tender) => {
        const pv = pendingVerifications.find((p) => p.paymentMethod === tender.paymentMethod)
        return {
          ...tender,
          ...(pv ? { reference: pv.reference } : {}),
        }
      }),
    }
    const offlinePayload: Record<string, unknown> = {
      ...basePayload,
      tenders: tenders.map((tender) => {
        const pv = pendingVerifications.find((p) => p.paymentMethod === tender.paymentMethod)
        return {
          ...tender,
          ...(pv ? { reference: pv.reference, pendingVerification: true } : {}),
        }
      }),
    }
    checkout.mutate({
      idempotencyKey,
      payload,
      offlinePayload,
      pendingVerifications,
      receipt: { total: exactTotal, items: cartLines.map(({ product, quantity }) => ({ name: product.name, quantity, price: product.price ?? 0 })) },
    })
  }

  if (catalog.isPending) return <LoadingState label="Syncing the server catalog…" />
  if (catalog.isError && !products.length) return <div className="view-stack"><PageIntro title={t('pos', language)} description="Checkout uses server-synced product prices." /><div className="state-card state-error" role="alert"><AlertTriangle /><span>{catalog.error.message}</span><Button variant="outline" onClick={() => void catalog.refetch()}>{t('retry', language)}</Button></div></div>

  return (
    <div className="view-stack">
      <PageIntro title={t('pos', language)} description="Fast, offline-ready checkout. The server remains the source of truth for every sale." action={<StatusChip tone={online ? 'good' : 'warning'}>{online ? t('online', language) : t('offline', language)}</StatusChip>} />
      {catalog.isError && products.length > 0 && <div className="inline-alert" role="status">Using the last server-synced catalog. New transactions will be queued while offline.</div>}
      <div className="pos-layout">
        <Panel className="catalog-panel">
          <div className="pos-search-row">
            <label className="search-control"><Search aria-hidden="true" /><input placeholder={t('searchProducts', language)} aria-label={t('searchProducts', language)} value={localSearch || globalSearch} onChange={(event) => setLocalSearch(event.target.value)} /></label>
            <Button variant="outline" onClick={() => setScannerTarget({ kind: 'product' })}><Barcode data-icon="inline-start" />{t('scanBarcode', language)}</Button>
            {canManageInventory && <Button variant="outline" onClick={() => setQuickAddOpen(true)}><Plus data-icon="inline-start" />{t('newItem', language)}</Button>}
          </div>
          {products.length > 0 && (
            <div className="tab-strip" style={{ marginBottom: 10 }} role="group" aria-label="Stock filter">
              <button type="button" className={`tab-pill${stockFilter === 'all' ? ' is-active' : ''}`} onClick={() => setStockFilter('all')}>All ({products.length})</button>
              <button type="button" className={`tab-pill${stockFilter === 'instock' ? ' is-active' : ''}`} onClick={() => setStockFilter('instock')}>In Stock</button>
              <button type="button" className={`tab-pill${stockFilter === 'low' ? ' is-active' : ''}`} onClick={() => setStockFilter('low')}>Low Stock</button>
            </div>
          )}
          {products.length ? (
            <div className="product-grid">
              {matchedProducts.map((product) => (
                <button className="pos-product" key={product.id} onClick={() => addProduct(product)} disabled={product.price == null || product.price <= 0}>
                  <span className="pos-product-icon"><ShoppingBag /></span>
                  <span className="pos-product-category">{product.category || 'Catalog'}</span>
                  <strong>{product.name}</strong>
                  <small>{product.sku || product.barcode || '—'}</small>
                  <span className="pos-product-footer">
                    <strong>{formatEtb(product.price, language)}</strong>
                    <span>{product.quantity == null ? 'Stock —' : `${product.quantity} available`}<Plus aria-hidden="true" /></span>
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No products in the synced catalog"
              description="Add products in Inventory or load the starter pack to seed 5 Ethiopian retail SKUs."
              action={canManageInventory ? (
                <Button variant="outline" onClick={() => onNavigate ? onNavigate('inventory') : (window.location.href = '/app/?view=inventory')}>
                  Open inventory to add products
                </Button>
              ) : <span className="form-hint">Ask a manager to set up the catalog.</span>}
            />
          )}
          {products.length > 0 && !matchedProducts.length && <EmptyState title={t('noResults', language)} />}
        </Panel>

        <Panel className="cart-panel">
          <div className="panel-heading"><div><p className="eyebrow">CHECKOUT</p><h2>{t('cart', language)}</h2></div><span className="cart-count">{cartLines.reduce((sum, line) => sum + line.quantity, 0)}</span></div>
          {cartLines.length ? (
            <div className="cart-lines">
              {cartLines.map(({ product, quantity }) => (
                <div className="cart-line" key={product.id}>
                  <div className="cart-line-main"><strong>{product.name}</strong><small>{formatEtb(product.price, language)} each</small></div>
                  <div className="quantity-control"><button aria-label={`Decrease ${product.name}`} onClick={() => changeQuantity(product.id, -1)}><Minus /></button><span>{quantity}</span><button aria-label={`Increase ${product.name}`} onClick={() => changeQuantity(product.id, 1)}><Plus /></button></div>
                  <strong className="cart-line-total">{formatEtb((product.price ?? 0) * quantity, language)}</strong>
                </div>
              ))}
            </div>
          ) : <div className="cart-empty"><span><ShoppingBag /></span><strong>Your sale starts here</strong><small>Tap a product to add it to the cart.</small></div>}
          <div className="cart-summary"><div><span>{t('subtotal', language)}</span><strong>{formatEtb(total, language)}</strong></div><small>Final totals and prices are validated by the server.</small></div>

          <div className="payment-section">
            <div className="payment-section-heading"><strong>{t('paymentMethod', language)}</strong><label className="toggle-control"><input type="checkbox" checked={splitTender} onChange={(event) => setSplitTender(event.target.checked)} /><span>{t('splitTender', language)}</span></label></div>
            {splitTender ? (
              <div className="split-tender-list">
                {tenderMethods.map(({ id, label }) => <label className="tender-row" key={id}><span>{label}</span><input aria-label={`${label} amount`} type="number" min="0" step="0.01" value={amounts[id]} onChange={(event) => setAmounts((current) => ({ ...current, [id]: event.target.value }))} /></label>)}
              </div>
            ) : (
              <div className="method-grid">
                {tenderMethods.map(({ id, label }) => <button key={id} className={`method-choice${method === id ? ' method-selected' : ''}`} onClick={() => { setMethod(id); setActionError(null) }}><span>{id === 'cash' ? <Wallet /> : id === 'credit' ? <CircleDollarSign /> : <span className="method-initial">{id === 'telebirr' ? 'T' : id === 'boa' ? 'B' : 'C'}</span>}</span>{label}{method === id && <Check className="method-check" />}</button>)}
              </div>
            )}
            {isCredit && (
              <label className="form-field compact-field">
                <span>{t('selectCustomer', language)}</span>
                <select value={retailerId} onChange={(event) => setRetailerId(event.target.value)}>
                  <option value="">Choose customer</option>
                  {retailers.map((item, index) => {
                    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
                    const bal = readNumber(row, 'owed', 'openBalanceEtb', 'outstandingBalanceEtb')
                    return (
                      <option key={String(row.id ?? index)} value={readText(row, 'id', 'retailerId') ?? ''}>
                        {readText(row, 'name', 'businessName') ?? 'Customer'}{bal != null ? ` · ${formatEtb(bal, language)}` : ''}
                      </option>
                    )
                  })}
                </select>
                {retailerQuery.isError && <small className="field-error">Could not load customers: {retailerQuery.error.message}</small>}
              </label>
            )}
            {digitalMethods.map(({ paymentMethod: digitalMethod }) => (
              <div className="digital-verify" key={digitalMethod}>
                <label className="form-field compact-field">
                  <span>{digitalMethod === 'telebirr' ? 'Telebirr' : digitalMethod === 'boa' ? 'BOA (Abyssinia)' : 'CBE Birr'} receipt QR / SMS / ref</span>
                  <input value={receiptText[digitalMethod] ?? ''} onChange={(event) => void handleReceiptInputChange(digitalMethod, event.target.value)} placeholder="Scan QR or paste SMS confirmation / reference" />
                </label>
                <div className="row-actions" style={{ justifyContent: 'flex-start' }}>
                  <Button type="button" variant="outline" size="sm" onClick={() => setScannerTarget({ kind: 'receipt', method: digitalMethod as 'telebirr' | 'cbe_birr' | 'boa' })}>
                    <Camera data-icon="inline-start" />Scan QR
                  </Button>
                  {online && (
                    <Button type="button" variant="outline" size="sm" onClick={() => verifyDigital.mutate({ selectedMethod: digitalMethod, text: receiptText[digitalMethod] ?? '' })} disabled={verifyDigital.isPending || !receiptText[digitalMethod]?.trim() || Boolean(localDuplicateError)}>
                      {verifiedReceipts[digitalMethod] === receiptText[digitalMethod]?.trim() ? 'L2 verified' : 'Verify receipt'}
                    </Button>
                  )}
                </div>
              </div>
            ))}
            {verificationMessage && <p className={duplicateReceipt ? 'form-error' : 'form-hint'} role={duplicateReceipt ? 'alert' : 'status'}>{verificationMessage}</p>}
          </div>

          {actionError && <p className="form-error" role="alert">{actionError}</p>}
          {checkout.isError && <p className="form-error" role="alert">{checkout.error.message}</p>}
          <div className="checkout-total"><span>Tendered</span><strong>{formatEtb(tenderTotal, language)}</strong></div>
          <Button className="checkout-button" size="lg" onClick={() => void submitCheckout()} disabled={!cartLines.length || checkout.isPending || !tenderMatches || (online && !digitalVerified) || Boolean(localDuplicateError)}>{checkout.isPending ? 'Saving sale…' : t('checkout', language)}<span>{formatEtb(total, language)}</span></Button>
          <p className="checkout-security">Each checkout carries a unique idempotency key. Queued sales stay on this device until server-confirmed.</p>
        </Panel>
      </div>

      <Panel className="sms-preview-panel">
        <div className="panel-heading"><div><p className="eyebrow">OPTIONAL IMPORT</p><h2>Preview an SMS sale</h2></div><MessageSquareText aria-hidden="true" /></div>
        <p className="panel-description">Paste a 127 Telebirr or CBE SMS to preview matched catalog items and amounts. This does not create a sale.</p>
        <div className="row-actions" style={{ justifyContent: 'flex-start' }}>
          <Button type="button" size="sm" variant="outline" onClick={() => setSmsText(SAMPLE_SMS_SALE_127)}>Sample 127 Telebirr SMS</Button>
          <Button type="button" size="sm" variant="outline" onClick={() => setSmsText(SAMPLE_SMS_SALE_CBE)}>Sample CBE Credit SMS</Button>
        </div>
        <label className="form-field"><span>SMS text</span><textarea rows={3} value={smsText} onChange={(event) => setSmsText(event.target.value)} placeholder="Paste the original bank or Telebirr SMS" /></label>
        <div className="modal-actions"><Button variant="outline" onClick={() => { setSmsText(''); smsPreview.reset() }}>Clear</Button><Button onClick={() => smsPreview.mutate()} disabled={!smsText.trim() || smsPreview.isPending}>{smsPreview.isPending ? 'Previewing…' : 'Preview SMS sale'}</Button></div>
        {smsPreview.isError && <p className="form-error" role="alert">{smsPreview.error.message}</p>}
        {smsPreview.isSuccess && <div className="sms-preview-result" role="status"><strong>Server preview · not a sale</strong><pre>{JSON.stringify(smsPreview.data, null, 2)}</pre></div>}
      </Panel>
      {scannerTarget && <ScannerPanel onResult={scanResult} onClose={closeScanner} />}
      {quickAddOpen && <QuickProductModal language={language} isSaving={quickCreate.isPending} error={quickCreate.error} onClose={() => setQuickAddOpen(false)} onSave={(values) => quickCreate.mutate(values)} />}
      {lastReceipt && <ReceiptModal receipt={lastReceipt} shopName={shopName} language={language} onClose={() => setLastReceipt(null)} />}
    </div>
  )
}

function QuickProductModal({ language, isSaving, error, onClose, onSave }: {
  language: Language
  isSaving: boolean
  error: unknown
  onClose: () => void
  onSave: (values: { name: string; sku: string; sellingPrice: number; costPrice: number; openingStock: number; barcode?: string }) => void
}) {
  const [name, setName] = useState('')
  const [sku, setSku] = useState(() => `SKU-${Math.floor(1000 + Math.random() * 9000)}`)
  const [sellingPrice, setSellingPrice] = useState('')
  const [costPrice, setCostPrice] = useState('0')
  const [openingStock, setOpeningStock] = useState('10')
  const [barcode, setBarcode] = useState('')
  return (
    <Modal title={t('addProduct', language)} onClose={onClose}>
      <form
        className="form-stack"
        onSubmit={(e) => {
          e.preventDefault()
          const sell = Number(sellingPrice)
          if (!name.trim() || !sku.trim() || !Number.isFinite(sell) || sell <= 0) return
          onSave({
            name,
            sku,
            sellingPrice: sell,
            costPrice: Math.max(0, Number(costPrice) || 0),
            openingStock: Math.max(0, Math.round(Number(openingStock) || 0)),
            barcode: barcode.trim() || undefined,
          })
        }}
      >
        <label className="form-field"><span>{t('product', language)}</span><input required value={name} onChange={(e) => setName(e.target.value)} autoFocus /></label>
        <div className="form-row">
          <label className="form-field"><span>{t('sku', language)}</span><input required value={sku} onChange={(e) => setSku(e.target.value)} /></label>
          <label className="form-field"><span>{t('barcode', language)}</span><input value={barcode} onChange={(e) => setBarcode(e.target.value)} /></label>
        </div>
        <div className="form-row">
          <label className="form-field"><span>{t('price', language)} (ETB)</span><input type="number" min="0.01" step="0.01" required value={sellingPrice} onChange={(e) => setSellingPrice(e.target.value)} /></label>
          <label className="form-field"><span>{t('cost', language)} (ETB)</span><input type="number" min="0" step="0.01" value={costPrice} onChange={(e) => setCostPrice(e.target.value)} /></label>
        </div>
        <label className="form-field"><span>{t('initialStock', language)}</span><input type="number" min="0" step="1" value={openingStock} onChange={(e) => setOpeningStock(e.target.value)} /></label>
        {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
        <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}>{isSaving ? 'Saving…' : t('saveProduct', language)}</Button></div>
      </form>
    </Modal>
  )
}

function ReceiptModal({ receipt, shopName, language, onClose }: { receipt: Receipt; shopName: string; language: Language; onClose: () => void }) {
  const dateBilingual = formatBilingualDate(receipt.createdAt)
  const whatsappText = [
    shopName,
    'SALES RECEIPT / የሽያጭ ደረሰኝ',
    dateBilingual,
    `Receipt / ደረሰኝ: ${receipt.reference}`,
    `Total / ድምር: ${formatEtb(receipt.total, language)}`,
    ...receipt.items.map((item) => `${item.quantity} × ${item.name} — ${formatEtb(item.price * item.quantity, language)}`),
    receipt.status === 'confirmed' ? 'Confirmed by server / በሰርቨሩ ተረጋግጧል' : 'Pending server confirmation / የሰርቨር ማረጋገጫ ይጠብቃል',
    'Thank you for shopping with us. / ስለገዙን እናመሰግናለን።',
    t('internalSlip', language),
  ].join('\n')

  return (
    <Modal title={receipt.status === 'confirmed' ? t('saleConfirmed', language) : t('pendingSync', language)} onClose={onClose}>
      <div className="receipt-print" aria-hidden="true">
        <strong>{shopName}</strong><span>DAILY CLOSE · 58 mm</span><span>{dateBilingual}</span><span>{receipt.reference}</span>
        {receipt.items.map((item, index) => <div key={`print-${item.name}-${index}`}><span>{item.quantity} × {item.name}</span><span>{formatEtb(item.price * item.quantity, language)}</span></div>)}
        <strong>Total: {formatEtb(receipt.total, language)}</strong>
        <span>{receipt.status === 'confirmed' ? t('saleConfirmed', language) : t('saleSavedOffline', language)}</span>
        <small>{t('internalSlip', language)}</small>
      </div>
      <div className="receipt-paper">
        <div className="receipt-brand">{shopName}</div>
        <div className="receipt-reference">{receipt.reference} · {dateBilingual}</div>
        <div className="receipt-items">{receipt.items.map((item, index) => <div key={`${item.name}-${index}`}><span>{item.quantity} × {item.name}</span><span>{formatEtb(item.price * item.quantity, language)}</span></div>)}</div>
        <div className="receipt-total"><span>Total</span><strong>{formatEtb(receipt.total, language)}</strong></div>
        <p>{receipt.status === 'confirmed' ? t('saleConfirmed', language) : t('saleSavedOffline', language)}</p>
        <small>{t('internalSlip', language)}</small>
      </div>
      <div className="modal-actions">
        <Button variant="outline" onClick={() => window.print()}>{t('printReceipt', language)}</Button>
        <Button onClick={() => window.open(`https://wa.me/?text=${encodeURIComponent(whatsappText)}`, '_blank', 'noopener,noreferrer')}>{t('whatsappReceipt', language)}</Button>
      </div>
    </Modal>
  )
}
