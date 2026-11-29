export type Language = 'en' | 'am';
export type Verification = 'verified' | 'unverified';
export type Shop = { id: string; name: string; phone: string; telegram: string; owed: number; overdueDays: number; lastSale: string; creditLimitEtb?: number | null };
export type Dashboard = { totalOwed: number; overdueTotal: number; paidToday: number; topOverdue: Shop[] };
export type ReviewItem = { id: string; shopName: string; amount: number; submittedAt: string; verification: Verification; receiptPhotoOnFile: boolean; source: string };
export type InventoryKPIs = {
  active_skus_count: number;
  total_units_on_hand: number;
  total_stock_value_cost_santim: number;
  total_stock_value_retail_santim: number;
  potential_retail_margin_santim: number;
  period_units_sold: number;
  period_revenue_santim: number;
  period_cogs_santim: number;
  period_gross_profit_santim: number;
  period_gross_margin_percentage: number;
  period_loss_cost_santim: number;
  period_loss_units: number;
  low_stock_sku_count: number;
  near_expiry_batches_count: number;
};

export type ProductItem = {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  base_uom: string;
  selling_price_santim: number;
  cost_price_santim: number;
  gross_margin_percentage: number;
  total_on_hand: number;
  min_stock_level: number;
};

export type ReplenishmentItem = {
  product_id: string;
  sku: string;
  name: string;
  base_uom: string;
  supplier_name: string;
  on_hand: number;
  reorder_point: number;
  recommended_order_quantity: number;
  packaging_suggestion: string;
  estimated_cost_santim: number;
  urgency: 'CRITICAL' | 'HIGH' | 'NORMAL';
};

export type Balance = { shopId: string; shopName: string; owed: number; overdue: number; updatedAt: string };
export type SaleInput = { shopId: string; amount: number; dueInDays: number };

export type RepaymentInput = {
  shopId: string;
  amount: number;
  paymentMethod: string;
  idempotencyKey: string;
  reference?: string;
  notes?: string;
};

export type InvoiceAllocation = {
  invoiceId: string;
  invoiceNumber: string;
  allocatedEtb: number;
  remainingEtb: number;
  state: string;
};

export type RepaymentResponse = {
  ok: boolean;
  repaymentId: string;
  amountEtb: number;
  paymentMethod: string;
  allocatedInvoices: InvoiceAllocation[];
  customerOutstandingEtb: number;
};

export type CreditInsights = {
  retailerId: string;
  retailerName: string;
  totalCreditExtendedEtb: number;
  totalRepaidEtb: number;
  currentOutstandingEtb: number;
  recoveryRatePercent: number;
  overdueInvoicesCount: number;
  riskTier: string;
  nextRecommendedAction: string;
};

// POS & Split Payments types
export type POSItem = { productId: string; quantity: number; unitPrice?: number };
export type POSTender = { paymentMethod: string; amount: number; reference?: string };
export type POSCheckoutInput = {
  idempotencyKey: string;
  items: POSItem[];
  tenders: POSTender[];
  shopId?: string;
  discount?: number;
  warehouseId?: string;
  notes?: string;
};
export type POSTenderSummary = { cashEtb: number; telebirrEtb: number; cbeEtb: number; creditEtb: number };
export type POSCheckoutResponse = {
  ok: boolean;
  invoiceId: string;
  invoiceNumber: string;
  subtotalEtb: number;
  discountEtb: number;
  totalEtb: number;
  tenders: POSTenderSummary;
  creditRemainingEtb: number;
  itemsCount: number;
  isIdempotentReplay: boolean;
};
export type POSProductLookup = {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  baseUom: string;
  sellingPriceEtb: number;
  costPriceEtb: number;
  onHand: number;
};
export type POSShiftSummary = {
  shiftDate: string;
  totalSalesEtb: number;
  totalTransactions: number;
  tenderBreakdown: { paymentMethod: string; totalEtb: number; percentageShare: number }[];
  topSellingSkus: { productId: string; sku: string; name: string; unitsSold: number; revenueEtb: number }[];
  stockAlerts: { productId: string; sku: string; name: string; onHand: number; minStockLevel: number; urgency: string; recommendation: string }[];
};

export type DailyClosePreview = {
  shiftDate: string;
  expectedCashEtb: number;
  cashInflowsEtb?: number;
  totalExpensesEtb?: number;
  voidedCashRefundsEtb?: number;
  expenseBreakdown?: Record<string, number>;
  expectedTelebirrEtb: number;
  expectedCbeEtb: number;
  digitalL2VerifiedCount: number;
  digitalUnverifiedCount: number;
  creditIssuedEtb: number;
  creditRepaidEtb: number;
  netReceivablesDeltaEtb: number;
  grossSalesEtb: number;
  isAlreadyClosed: boolean;
  closedAt: string | null;
  existingVarianceEtb: number | null;
};

export type DailyCloseSubmitInput = {
  idempotencyKey: string;
  shiftDate: string;
  countedCashEtb: number;
  varianceReasonNote?: string;
  allowReopen?: boolean;
};

export type DailyCloseResult = {
  ok: boolean;
  closeoutId: string;
  shiftDate: string;
  expectedCashEtb: number;
  countedCashEtb: number;
  cashVarianceEtb: number;
  expectedTelebirrEtb: number;
  expectedCbeEtb: number;
  creditIssuedEtb: number;
  creditRepaidEtb: number;
  netReceivablesDeltaEtb: number;
  varianceReasonNote?: string | null;
  closedAt: string;
};

export type ExpenseCategory =
  | 'transport'
  | 'utilities'
  | 'supplies'
  | 'staff_allowance'
  | 'supplier_cash'
  | 'other';

export type ExpenseInput = {
  idempotencyKey: string;
  amount: number;
  category: ExpenseCategory;
  note: string;
  reference?: string;
  expenseDate?: string;
};

export type ExpenseRecord = {
  ok?: boolean;
  expenseId: string;
  shiftDate: string;
  amountEtb: number;
  amountSantim: number;
  category: string;
  note: string;
  reference?: string | null;
  recordedAt: string;
  isIdempotentReplay?: boolean;
};

export type ExpenseListResponse = {
  shiftDate: string;
  totalExpensesEtb: number;
  totalExpensesSantim: number;
  breakdownEtb: Record<string, number>;
  expenses: ExpenseRecord[];
};

export type POSVoidInput = {
  reason: string;
  idempotencyKey: string;
};

export type POSVoidResponse = {
  ok: boolean;
  invoiceId: string;
  invoiceNumber: string;
  totalEtb: number;
  cashRefundEtb: number;
  restoredUnits: number;
  reason: string;
  voidedAt: string;
  isIdempotentReplay: boolean;
};

export type DailyBriefingWhatHappened = {
  shiftDate: string;
  grossSalesEtb: number;
  netCashCollectedEtb: number;
  cashExpensesEtb?: number;
  netCashFlowEtb?: number;
  voidedSalesCount?: number;
  digitalTransfersTotalEtb: number;
  creditDeltaEtb: number;
  cashVarianceEtb: number;
  varianceStatus: string;
  salesGrowthVs7dayAvgPct: number;
  totalCogsEtb?: number;
  grossProfitEtb?: number;
  grossMarginPct?: number;
};

export type DailyBriefingTopSKU = {
  sku: string;
  name: string;
  unitsSold: number;
  revenueEtb: number;
};

export type DailyBriefingWhyItHappened = {
  topRevenueSkus: DailyBriefingTopSKU[];
  cashVarianceNarrative: string;
  creditExpansionNarrative: string;
  tenderMixNarrative: string;
  grossMarginNarrative?: string;
  expenseInsightNarrative?: string;
};

export type DailyBriefingActionItem = {
  priority: number;
  category: string;
  title: string;
  description: string;
  urgency: string;
};

export type MarginCompressionAlert = {
  productId: string;
  sku: string;
  name: string;
  sellingPriceEtb: number;
  sellingPriceSantim: number;
  costPriceEtb: number;
  costPriceSantim: number;
  previousCostSantim?: number;
  newCostSantim?: number;
  marginPct: number;
  severity: string;
  recommendedSellingPriceEtb: number;
  recommendedSellingPriceSantim: number;
  recommendedAction: string;
};

export type BatchHealthAlert = {
  alertType: string;
  productId: string;
  sku: string;
  name: string;
  batchNumber?: string | null;
  expiryDate?: string | null;
  daysRemaining?: number | null;
  quantity: number;
  atRiskValueEtb: number;
  atRiskValueSantim: number;
  urgency: string;
  recommendedAction: string;
};

export type DailyBriefingWhatToDoTomorrow = {
  prioritizedActions: DailyBriefingActionItem[];
  marginCompressionAlerts?: MarginCompressionAlert[];
  batchHealthAlerts?: BatchHealthAlert[];
};

export type DailyBriefing = {
  shiftDate: string;
  whatHappened: DailyBriefingWhatHappened;
  whyItHappened: DailyBriefingWhyItHappened;
  whatToDoTomorrow: DailyBriefingWhatToDoTomorrow;
};

// -----------------------------------------------------------------------------
// Digital Payment Verification & Leakage Audit Types
// -----------------------------------------------------------------------------
export type DigitalVerifyInput = {
  receiptTextOrReference: string;
  paymentLineId?: string;
  expectedAmountEtb?: number;
};

export type DigitalVerifyResponse = {
  verificationId: string;
  tenantId: string;
  paymentLineId: string;
  provider: string;
  reference: string;
  amountEtb: number;
  evidenceLevel: string;
  isAutoMatched: boolean;
  payerName?: string;
  payerPhone?: string;
  verifiedAt: string;
};

export type UnverifiedPaymentQueueItem = {
  paymentLineId: string;
  amountEtb: number;
  amountSantim: number;
  valueDate: string;
  sourceRef?: string;
  rawReference?: string;
  counterpartyName?: string;
  counterpartyAccount?: string;
  providerGuess: string;
  createdAt: string;
};

export type DigitalLeakageAudit = {
  asOfDate?: string;
  totalDigitalVolumeEtb: number;
  verifiedDigitalVolumeEtb: number;
  unverifiedDigitalVolumeEtb: number;
  leakageRiskRatePercent: number;
  verifiedCount: number;
  unverifiedCount: number;
  unverifiedLines: UnverifiedPaymentQueueItem[];
};

export type POSCatalogProduct = {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  retailPriceSantim: number;
  retailPriceEtb: number;
  costPriceSantim: number;
  quantityOnHand: number;
  minStockLevel: number;
  updatedAt: string;
};

export type POSCatalogCustomer = {
  id: string;
  name: string;
  phone: string | null;
  openBalanceSantim: number;
  openBalanceEtb: number;
  updatedAt: string;
};

export type POSCatalogSyncResponse = {
  products: POSCatalogProduct[];
  customers: POSCatalogCustomer[];
  serverTime: string;
};

// Module 006: Stock Receiving, Suppliers & Margin Health types
export type SupplierItem = {
  id: string;
  name: string;
  phone: string | null;
  tin_number?: string | null;
  lead_time_days: number;
  payment_terms_days: number;
  outstanding_payable_santim?: number;
  outstanding_payable_etb?: number;
};

export type SupplierCreateInput = {
  name: string;
  phone?: string;
  tin_number?: string;
  lead_time_days?: number;
  payment_terms_days?: number;
};

export type ReceiveBatchItemInput = {
  productId: string;
  quantity: number;
  unitCostEtb?: number;
  unitCostSantim?: number;
  batchNumber?: string;
  expiryDate?: string;
};

export type ReceiveBatchInput = {
  idempotencyKey: string;
  warehouseId?: string;
  supplierId?: string;
  paymentStatus: 'paid_cash' | 'paid_transfer' | 'supplier_credit';
  paymentReference?: string;
  supplierInvoiceNumber?: string;
  costingMethod?: 'wac' | 'latest';
  notes?: string;
  items: ReceiveBatchItemInput[];
};

export type ReceiveBatchLineOut = {
  productId: string;
  sku: string;
  name: string;
  quantity: number;
  unitCostSantim: number;
  unitCostEtb: number;
  previousCostSantim: number;
  newCostSantim: number;
  newOnHand: number;
  batchNumber?: string | null;
  expiryDate?: string | null;
  movementId: string;
  marginPctAfter: number;
  marginCompressed: boolean;
};

export type ReceiveBatchResponse = {
  ok: boolean;
  receiptId: string;
  purchaseOrderId?: string | null;
  warehouseId: string;
  supplierId?: string | null;
  paymentStatus: string;
  evidenceLevel?: string | null;
  paymentReference?: string | null;
  totalCostSantim: number;
  totalCostEtb: number;
  supplierPayableSantim: number;
  supplierPayableEtb: number;
  itemsCount: number;
  items: ReceiveBatchLineOut[];
  marginAlertsTriggered: MarginCompressionAlert[];
  isIdempotentReplay: boolean;
  receivedAt: string;
};

export type MarginHealthReport = {
  periodDays: number;
  periodRevenueSantim: number;
  periodRevenueEtb: number;
  periodCogsSantim: number;
  periodCogsEtb: number;
  periodGrossProfitSantim: number;
  periodGrossProfitEtb: number;
  periodGrossMarginPercentage: number;
  totalStockValueCostSantim: number;
  totalStockValueRetailSantim: number;
  marginCompressionAlerts: MarginCompressionAlert[];
  nearExpiryAlerts: BatchHealthAlert[];
  overstockAlerts: BatchHealthAlert[];
  recentCostChanges: {
    productId: string;
    sku: string;
    name: string;
    previousCostSantim: number;
    newCostSantim: number;
    deltaSantim: number;
    receivedAt: string;
  }[];
};

// Module 007: Bilingual Receipt Sharing types
export type POSReceiptLineItemDTO = {
  productId: string;
  sku: string;
  name: string;
  quantity: number;
  uom: string;
  unitPriceSantim: number;
  unitPriceEtb: number;
  subtotalSantim: number;
  subtotalEtb: number;
};

export type POSReceiptTenderDTO = {
  method: string;
  labelEn: string;
  labelAm: string;
  amountSantim: number;
  amountEtb: number;
  reference?: string | null;
  evidenceLevel?: string | null;
  statusLabelEn: string;
  statusLabelAm: string;
};

export type POSReceiptResponse = {
  receiptType: 'pos';
  invoiceId: string;
  receiptNumber: string;
  dateTimeIso: string;
  dateTimeEatFormatted: string;
  shopName: string;
  shopPhone?: string | null;
  shopTin?: string | null;
  customerId: string;
  customerName: string;
  customerPhone?: string | null;
  items: POSReceiptLineItemDTO[];
  subtotalSantim: number;
  subtotalEtb: number;
  discountSantim: number;
  discountEtb: number;
  totalSantim: number;
  totalEtb: number;
  tenders: POSReceiptTenderDTO[];
  creditAddedSantim: number;
  creditAddedEtb: number;
  invoiceRemainingSantim: number;
  invoiceRemainingEtb: number;
  customerOpenBalanceSantim: number;
  customerOpenBalanceEtb: number;
  textBilingual: string;
  textAm: string;
  textEn: string;
  escposLines: string[];
};

export type RepaymentReceiptAllocationDTO = {
  invoiceId: string;
  invoiceNumber: string;
  allocatedSantim: number;
  allocatedEtb: number;
  remainingSantim: number;
  remainingEtb: number;
  state: string;
};

export type RepaymentReceiptResponse = {
  receiptType: 'repayment';
  repaymentId: string;
  receiptNumber: string;
  dateTimeIso: string;
  dateTimeEatFormatted: string;
  shopName: string;
  shopPhone?: string | null;
  shopTin?: string | null;
  customerId: string;
  customerName: string;
  customerPhone?: string | null;
  previousBalanceSantim: number;
  previousBalanceEtb: number;
  amountPaidSantim: number;
  amountPaidEtb: number;
  remainingBalanceSantim: number;
  remainingBalanceEtb: number;
  paymentMethod: string;
  reference?: string | null;
  evidenceLevel: string;
  notes?: string | null;
  allocations: RepaymentReceiptAllocationDTO[];
  textBilingual: string;
  textAm: string;
  textEn: string;
  escposLines: string[];
};

export type ReceiptLogShareInput = {
  idempotencyKey: string;
  receiptType: 'pos' | 'repayment';
  resourceId: string;
  channel: 'whatsapp' | 'bluetooth_thermal' | 'copy';
  language?: 'en' | 'am' | 'bilingual';
  recipientPhone?: string;
};

export type ReceiptLogShareResponse = {
  ok: boolean;
  eventId: string;
  receiptType: string;
  resourceId: string;
  channel: string;
  language: string;
  isIdempotentReplay: boolean;
  loggedAt: string;
};

export type RetailerShareLinkResponse = {
  ok: boolean;
  retailerId: string;
  shopName: string;
  sig: string;
  sharePath: string;
  shareUrl: string;
};

export type StarterPackSeedResponse = {
  ok: boolean;
  already_populated: boolean;
  products_created: number;
  customers_created: number;
  message?: string;
};

export type CsvProductImportResponse = {
  status: string;
  imported_count: number;
  failed_count: number;
  errors: Array<{ row: number; sku: string; error: string }>;
};

// Auth types
export type AuthUser = { id: string; displayName: string; role: string; tenantId: string; tenantName: string };
export type LoginResponse = { ok: boolean; token: string; user: AuthUser };

const TOKEN_KEY = 'dailyclose-token';
const USER_KEY = 'dailyclose-user';

const config = {
  mock: import.meta.env?.VITE_MOCK_MODE !== 'false',
  baseUrl: String(import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, ''),
};

// These versioned JSON routes need an adapter in the uploaded FastAPI backend.
// Its current routes return HTML/forms, so mock mode is the safe default.
const routes = {
  dashboard: '/api/v1/dashboard/today',
  overdue: '/api/v1/shops/overdue',
  sales: '/api/v1/sales',
  reviewQueue: '/api/v1/review-queue',
  publicBalances: '/api/v1/public/balances',
  authLogin: '/api/v1/auth/login',
  authRegisterShop: '/api/v1/auth/register-shop',
  authLogout: '/api/v1/auth/logout',
  authMe: '/api/v1/auth/me',
  teamMembers: '/api/v1/team/members',
  inventoryDashboard: '/api/v1/inventory/dashboard',
  inventoryProducts: '/api/v1/inventory/products',
  inventorySeedStarterPack: '/api/v1/inventory/seed-starter-pack',
  inventoryImportProducts: '/api/v1/inventory/import/products',
  inventoryReplenishment: '/api/v1/inventory/replenishment',
  inventoryReceive: '/api/v1/inventory/movements/receive',
  inventoryReceiveBatch: '/api/v1/inventory/receive-batch',
  inventorySuppliers: '/api/v1/inventory/suppliers',
  inventoryMarginHealth: '/api/v1/inventory/margin-health',
  inventoryWarehouses: '/api/v1/inventory/warehouses',
  repayments: '/api/v1/credits/repayments',
  creditInsights: '/api/v1/credits',
  posCheckout: '/api/v1/pos/checkout',
  posLookup: '/api/v1/pos/products/lookup',
  posSmsSalePreview: '/api/v1/pos/sms-sale-preview',
  posShiftSummary: '/api/v1/pos/shift-summary',
  posSales: '/api/v1/pos/sales',
  expenses: '/api/v1/expenses',
  dailyClosePreview: '/api/v1/daily-close/preview',
  dailyCloseSubmit: '/api/v1/daily-close/submit',
  dailyCloseBriefing: '/api/v1/daily-close/briefing',
  verifyDigital: '/api/v1/payments/verify-digital',
  unverifiedQueue: '/api/v1/payments/unverified-queue',
  digitalLeakageAudit: '/api/v1/payments/digital-leakage-audit',
  posCatalogSync: '/api/v1/pos/catalog-sync',
  receiptsPos: '/api/v1/receipts/pos',
  receiptsRepayment: '/api/v1/receipts/repayment',
  receiptsLogShare: '/api/v1/receipts/log-share',
  retailers: '/api/v1/retailers',
} as const;

const shops: Shop[] = [
  { id: 'shop-1', name: 'Kebede Mini Market', phone: '+251 911 234 567', telegram: 'kebede_minimarket', owed: 126400, overdueDays: 18, lastSale: '2 days ago' },
  { id: 'shop-2', name: 'Selam Wholesale', phone: '+251 922 555 010', telegram: 'selam_wholesale', owed: 89200, overdueDays: 12, lastSale: 'yesterday' },
  { id: 'shop-3', name: 'Bole Corner Shop', phone: '+251 933 120 084', telegram: 'bole_corner', owed: 64500, overdueDays: 9, lastSale: '4 days ago' },
  { id: 'shop-4', name: 'Meklit Grocers', phone: '+251 911 908 211', telegram: 'meklit_grocers', owed: 48200, overdueDays: 7, lastSale: 'today' },
  { id: 'shop-5', name: 'Addis Fresh Mart', phone: '+251 944 003 390', telegram: 'addis_fresh', owed: 31600, overdueDays: 4, lastSale: '3 days ago' },
  { id: 'shop-6', name: 'Kirkos Traders', phone: '+251 955 017 220', telegram: 'kirkos_traders', owed: 18800, overdueDays: 2, lastSale: 'today' },
];

const mockDashboard: Dashboard = { totalOwed: 378700, overdueTotal: 359900, paidToday: 42800, topOverdue: shops.slice(0, 5) };

const mockInventoryKPIs: InventoryKPIs = {
  active_skus_count: 18,
  total_units_on_hand: 2840,
  total_stock_value_cost_santim: 42500000,
  total_stock_value_retail_santim: 58900000,
  potential_retail_margin_santim: 16400000,
  period_units_sold: 430,
  period_revenue_santim: 8900000,
  period_cogs_santim: 6400000,
  period_gross_profit_santim: 2500000,
  period_gross_margin_percentage: 28.09,
  period_loss_cost_santim: 45000,
  period_loss_units: 3,
  low_stock_sku_count: 2,
  near_expiry_batches_count: 1,
};

const mockProducts: ProductItem[] = [
  { id: 'p-1', sku: 'OIL-5L', barcode: '600123456789', name: 'Sunflower Cooking Oil 5L', base_uom: 'jerrycan', selling_price_santim: 120000, cost_price_santim: 95000, gross_margin_percentage: 20.83, total_on_hand: 140, min_stock_level: 30 },
  { id: 'p-2', sku: 'SUGAR-50KG', barcode: '600987654321', name: 'Wonji White Sugar 50kg', base_uom: 'sack', selling_price_santim: 650000, cost_price_santim: 580000, gross_margin_percentage: 10.77, total_on_hand: 45, min_stock_level: 20 },
  { id: 'p-3', sku: 'RICE-25KG', barcode: '600555444333', name: 'Basmati Rice 25kg Bag', base_uom: 'bag', selling_price_santim: 380000, cost_price_santim: 290000, gross_margin_percentage: 23.68, total_on_hand: 8, min_stock_level: 25 },
  { id: 'p-4', sku: 'SOAP-BOX', barcode: '600111222333', name: 'Laundry Soap Box (24pcs)', base_uom: 'box', selling_price_santim: 180000, cost_price_santim: 125000, gross_margin_percentage: 30.56, total_on_hand: 85, min_stock_level: 40 },
  { id: 'p-5', sku: 'MILK-CART', barcode: '600444333222', name: 'UHT Milk Carton (12x1L)', base_uom: 'carton', selling_price_santim: 145000, cost_price_santim: 110000, gross_margin_percentage: 24.14, total_on_hand: 3, min_stock_level: 15 },
];

const mockReplenishment: ReplenishmentItem[] = [
  { product_id: 'p-5', sku: 'MILK-CART', name: 'UHT Milk Carton (12x1L)', base_uom: 'carton', supplier_name: 'Shola Dairy', on_hand: 3, reorder_point: 20, recommended_order_quantity: 30, packaging_suggestion: '30 cartons', estimated_cost_santim: 3300000, urgency: 'CRITICAL' },
  { product_id: 'p-3', sku: 'RICE-25KG', name: 'Basmati Rice 25kg Bag', base_uom: 'bag', supplier_name: 'Modjo Grain Importers', on_hand: 8, reorder_point: 25, recommended_order_quantity: 40, packaging_suggestion: '40 bags', estimated_cost_santim: 11600000, urgency: 'HIGH' },
];

const mockReviews: ReviewItem[] = [
  { id: 'review-1', shopName: 'Selam Wholesale', amount: 32000, submittedAt: 'Today, 09:18', verification: 'verified', receiptPhotoOnFile: true, source: 'Telebirr statement line' },
  { id: 'review-2', shopName: 'Meklit Grocers', amount: 18500, submittedAt: 'Yesterday, 17:42', verification: 'unverified', receiptPhotoOnFile: true, source: 'Receipt photo only' },
  { id: 'review-3', shopName: 'Kebede Mini Market', amount: 54000, submittedAt: 'Yesterday, 13:07', verification: 'verified', receiptPhotoOnFile: false, source: 'Buyer confirmation' },
];
// Fixed display fixtures. No balance or payment status is derived in the client.
const mockBalances: Record<string, Balance> = {
  'shop-1': { shopId: 'shop-1', shopName: 'Kebede Mini Market', owed: 126400, overdue: 78368, updatedAt: 'Today, 08:30' },
  'shop-2': { shopId: 'shop-2', shopName: 'Selam Wholesale', owed: 89200, overdue: 55304, updatedAt: 'Today, 08:30' },
  'shop-3': { shopId: 'shop-3', shopName: 'Bole Corner Shop', owed: 64500, overdue: 39990, updatedAt: 'Today, 08:30' },
  'shop-4': { shopId: 'shop-4', shopName: 'Meklit Grocers', owed: 48200, overdue: 29884, updatedAt: 'Today, 08:30' },
  'shop-5': { shopId: 'shop-5', shopName: 'Addis Fresh Mart', owed: 31600, overdue: 19592, updatedAt: 'Today, 08:30' },
  'shop-6': { shopId: 'shop-6', shopName: 'Kirkos Traders', owed: 18800, overdue: 11656, updatedAt: 'Today, 08:30' },
};

const mockDailyClosePreview: DailyClosePreview = {
  shiftDate: new Date().toISOString().slice(0, 10),
  expectedCashEtb: 14250.00,
  expectedTelebirrEtb: 8600.00,
  expectedCbeEtb: 12400.00,
  digitalL2VerifiedCount: 8,
  digitalUnverifiedCount: 0,
  creditIssuedEtb: 4500.00,
  creditRepaidEtb: 3200.00,
  netReceivablesDeltaEtb: 1300.00,
  grossSalesEtb: 36750.00,
  isAlreadyClosed: false,
  closedAt: null,
  existingVarianceEtb: null,
};

const mockDailyBriefing: DailyBriefing = {
  shiftDate: new Date().toISOString().slice(0, 10),
    whatHappened: {
    shiftDate: new Date().toISOString().slice(0, 10),
    grossSalesEtb: 36750.00,
    netCashCollectedEtb: 14250.00,
    digitalTransfersTotalEtb: 21000.00,
    creditDeltaEtb: 1300.00,
    cashVarianceEtb: 0.00,
    varianceStatus: 'BALANCED',
    salesGrowthVs7dayAvgPct: 14.5,
    totalCogsEtb: 26420.00,
    grossProfitEtb: 10330.00,
    grossMarginPct: 28.11,
  },
  whyItHappened: {
    topRevenueSkus: [
      { sku: 'OIL-5L', name: 'Sunflower Cooking Oil 5L', unitsSold: 12, revenueEtb: 14400.00 },
      { sku: 'SUGAR-50KG', name: 'Wonji White Sugar 50kg', unitsSold: 2, revenueEtb: 13000.00 },
      { sku: 'SOAP-BOX', name: 'Laundry Soap Box (24pcs)', unitsSold: 4, revenueEtb: 7200.00 },
    ],
    cashVarianceNarrative: 'Physical cash counted perfectly matches recorded POS transactions and credit collections.',
    creditExpansionNarrative: 'Net receivables expanded by 1,300.00 ETB (Issued: 4,500.00 ETB, Repaid: 3,200.00 ETB).',
    tenderMixNarrative: 'Settlement mix: Cash 40.4%, Telebirr 24.4%, CBE Birr 35.2%. All digital transfers L2 verified.',
    grossMarginNarrative: 'Realized Gross Profit: 10,330.00 ETB (28.11% margin on 36,750.00 ETB revenue and 26,420.00 ETB COGS).',
  },
  whatToDoTomorrow: {
    prioritizedActions: [
      {
        priority: 1,
        category: 'INVENTORY',
        title: 'Reorder Fast-Moving SKU: UHT Milk Carton (12x1L)',
        description: 'Stock is at 3 carton (minimum threshold: 15). Place replenishment order with supplier to avoid lost revenue.',
        urgency: 'HIGH',
      },
      {
        priority: 2,
        category: 'CREDIT_COLLECTION',
        title: 'Collect Overdue Debt from Kebede Mini Market',
        description: 'Invoice INV-0042 (78,368.00 ETB) is overdue. Send SMS / Telegram reminder.',
        urgency: 'HIGH',
      },
      {
        priority: 3,
        category: 'LIQUIDITY_AUDIT',
        title: 'Bank Drawer Cash Float',
        description: 'Cash drawer contains 14,250.00 ETB. Deposit surplus cash into CBE/Telebirr account to secure shop overnight.',
        urgency: 'MEDIUM',
      },
    ],
  },
};

const mockUnverifiedQueue: UnverifiedPaymentQueueItem[] = [
  {
    paymentLineId: 'line-mock-01',
    amountEtb: 450.0,
    amountSantim: 45000,
    valueDate: new Date().toISOString().slice(0, 10),
    sourceRef: 'POS-TELEBIRR-PENDING',
    rawReference: 'POS tender via Telebirr',
    counterpartyName: 'Kebede Mini Market',
    counterpartyAccount: '+251911234567',
    providerGuess: 'telebirr',
    createdAt: new Date().toISOString(),
  },
  {
    paymentLineId: 'line-mock-02',
    amountEtb: 1200.0,
    amountSantim: 120000,
    valueDate: new Date().toISOString().slice(0, 10),
    sourceRef: 'POS-CBE-PENDING',
    rawReference: 'POS tender via CBE Birr',
    counterpartyName: 'Selam Wholesale',
    counterpartyAccount: '+251922555010',
    providerGuess: 'cbe',
    createdAt: new Date().toISOString(),
  },
];

const mockSuppliers: SupplierItem[] = [
  { id: 'sup-1', name: 'Adama Edible Oil Mill', phone: '+251911220011', tin_number: '0012345678', lead_time_days: 3, payment_terms_days: 14, outstanding_payable_santim: 0, outstanding_payable_etb: 0 },
  { id: 'sup-2', name: 'Wonji Sugar Distribution', phone: '+251922334455', tin_number: '0098765432', lead_time_days: 5, payment_terms_days: 30, outstanding_payable_santim: 4500000, outstanding_payable_etb: 45000 },
  { id: 'sup-3', name: 'Shola Dairy Enterprise', phone: '+251933445566', tin_number: null, lead_time_days: 2, payment_terms_days: 7, outstanding_payable_santim: 0, outstanding_payable_etb: 0 },
];

const mockMarginHealth: MarginHealthReport = {
  periodDays: 30,
  periodRevenueSantim: 8900000,
  periodRevenueEtb: 89000,
  periodCogsSantim: 6400000,
  periodCogsEtb: 64000,
  periodGrossProfitSantim: 2500000,
  periodGrossProfitEtb: 25000,
  periodGrossMarginPercentage: 28.09,
  totalStockValueCostSantim: 42500000,
  totalStockValueRetailSantim: 58900000,
  marginCompressionAlerts: [
    {
      productId: 'p-2',
      sku: 'SUGAR-50KG',
      name: 'Wonji White Sugar 50kg',
      sellingPriceEtb: 6500,
      sellingPriceSantim: 650000,
      costPriceEtb: 5950,
      costPriceSantim: 595000,
      previousCostSantim: 580000,
      newCostSantim: 595000,
      marginPct: 8.46,
      severity: 'WARNING',
      recommendedSellingPriceEtb: 7000,
      recommendedSellingPriceSantim: 700000,
      recommendedAction: 'Retail margin is 8.46% (below 10% target). Restock cost rose from 5800.00 to 5950.00 ETB. Adjust retail price from 6500.00 ETB to 7000.00 ETB.',
    },
  ],
  nearExpiryAlerts: [],
  overstockAlerts: [],
  recentCostChanges: [],
};

const mockLeakageAudit: DigitalLeakageAudit = {
  asOfDate: new Date().toISOString().slice(0, 10),
  totalDigitalVolumeEtb: 8450.0,
  verifiedDigitalVolumeEtb: 6800.0,
  unverifiedDigitalVolumeEtb: 1650.0,
  leakageRiskRatePercent: 19.53,
  verifiedCount: 8,
  unverifiedCount: 2,
  unverifiedLines: mockUnverifiedQueue,
};

async function mockResponse<T>(path: string, init?: RequestInit): Promise<T> {
  await new Promise((resolve) => window.setTimeout(resolve, 140));
  if (path === routes.dashboard) return { ...mockDashboard, topOverdue: mockDashboard.topOverdue.map((shop) => ({ ...shop })) } as T;
  if (path === routes.overdue) return shops.map((shop) => ({ ...shop })) as T;
  if (path === routes.inventoryDashboard) return { kpis: mockInventoryKPIs } as T;
  if (path.startsWith(routes.inventoryProducts)) return { products: mockProducts } as T;
  if (path.startsWith(routes.inventoryReplenishment)) return { recommendations: mockReplenishment, total_estimated_reorder_cost_santim: 14900000 } as T;
  if (path === routes.inventoryWarehouses) return { warehouses: [{ id: 'wh-1', code: 'MAIN', name: 'Main Depot' }] } as T;
  if (path === routes.inventorySuppliers && (!init?.method || init.method === 'GET')) return { suppliers: mockSuppliers } as T;
  if (path === routes.inventorySuppliers && init?.method === 'POST') {
    const body = init?.body ? JSON.parse(String(init.body)) : {};
    const newSup: SupplierItem = { id: 'sup-' + Date.now(), name: body.name || 'New Supplier', phone: body.phone || null, tin_number: body.tin_number || null, lead_time_days: 7, payment_terms_days: 0 };
    mockSuppliers.push(newSup);
    return newSup as T;
  }
  if (path.startsWith(routes.inventoryMarginHealth)) return { ...mockMarginHealth } as T;
  if (path === routes.inventoryReceiveBatch && init?.method === 'POST') {
    const body = init?.body ? JSON.parse(String(init.body)) as ReceiveBatchInput : { idempotencyKey: 'mock', paymentStatus: 'paid_cash' as const, items: [] };
    const totalSantim = (body.items || []).reduce((acc, it) => acc + it.quantity * Math.round((it.unitCostEtb || 0) * 100), 0);
    return {
      ok: true,
      receiptId: 'mock-rcv-' + Date.now(),
      warehouseId: body.warehouseId || 'wh-1',
      supplierId: body.supplierId || null,
      paymentStatus: body.paymentStatus || 'paid_cash',
      evidenceLevel: body.paymentStatus === 'paid_transfer' ? 'L2' : (body.paymentStatus === 'paid_cash' ? 'L3' : null),
      paymentReference: body.paymentReference || null,
      totalCostSantim: totalSantim,
      totalCostEtb: totalSantim / 100,
      supplierPayableSantim: body.paymentStatus === 'supplier_credit' ? totalSantim : 0,
      supplierPayableEtb: body.paymentStatus === 'supplier_credit' ? totalSantim / 100 : 0,
      itemsCount: (body.items || []).length,
      items: [],
      marginAlertsTriggered: [],
      isIdempotentReplay: false,
      receivedAt: new Date().toISOString(),
    } as T;
  }
  if (path === routes.inventoryReceive && init?.method === 'POST') return { ok: true } as T;
  if (path === routes.reviewQueue) return mockReviews.map((item) => ({ ...item })) as T;
  if (path.startsWith(routes.dailyClosePreview)) return { ...mockDailyClosePreview } as T;
  if (path === routes.dailyCloseSubmit && init?.method === 'POST') {
    const body = init?.body ? JSON.parse(String(init.body)) : {};
    return {
      ok: true,
      closeoutId: 'mock-closeout-1',
      shiftDate: body.shiftDate || new Date().toISOString().slice(0, 10),
      expectedCashEtb: mockDailyClosePreview.expectedCashEtb,
      countedCashEtb: body.countedCashEtb || 0,
      cashVarianceEtb: (body.countedCashEtb || 0) - mockDailyClosePreview.expectedCashEtb,
      expectedTelebirrEtb: mockDailyClosePreview.expectedTelebirrEtb,
      expectedCbeEtb: mockDailyClosePreview.expectedCbeEtb,
      creditIssuedEtb: mockDailyClosePreview.creditIssuedEtb,
      creditRepaidEtb: mockDailyClosePreview.creditRepaidEtb,
      netReceivablesDeltaEtb: mockDailyClosePreview.netReceivablesDeltaEtb,
      varianceReasonNote: body.varianceReasonNote || null,
      closedAt: new Date().toISOString(),
    } as T;
  }
  if (path.startsWith(routes.dailyCloseBriefing)) return { ...mockDailyBriefing } as T;
  if (path === routes.verifyDigital && init?.method === 'POST') {
    const body = init?.body ? JSON.parse(String(init.body)) : {};
    return {
      verificationId: 'mock-verify-01',
      tenantId: 'mock-tenant-01',
      paymentLineId: body.paymentLineId || 'line-mock-01',
      provider: 'telebirr',
      reference: 'TB9988776655',
      amountEtb: body.expectedAmountEtb || 450.0,
      evidenceLevel: 'L2',
      isAutoMatched: true,
      payerName: 'Kebede Tesfaye',
      payerPhone: '+251911234567',
      verifiedAt: new Date().toISOString(),
    } as T;
  }
  if (path.startsWith(routes.unverifiedQueue)) return [...mockUnverifiedQueue] as T;
  if (path.startsWith(routes.digitalLeakageAudit)) return { ...mockLeakageAudit } as T;
  if (path.startsWith(routes.posCatalogSync)) {
    return {
      products: mockProducts.map((p) => ({
        id: p.id,
        sku: p.sku,
        barcode: p.barcode,
        name: p.name,
        retailPriceSantim: p.selling_price_santim,
        retailPriceEtb: Math.round(p.selling_price_santim / 100 * 100) / 100,
        costPriceSantim: p.cost_price_santim,
        quantityOnHand: p.total_on_hand,
        minStockLevel: p.min_stock_level,
        updatedAt: new Date().toISOString(),
      })),
      customers: shops.map((s) => ({
        id: s.id,
        name: s.name,
        phone: s.phone,
        openBalanceSantim: s.owed,
        openBalanceEtb: Math.round(s.owed / 100 * 100) / 100,
        updatedAt: new Date().toISOString(),
      })),
      serverTime: new Date().toISOString(),
    } as T;
  }

  if (path.startsWith(`${routes.receiptsPos}/`)) {
    const invoiceId = decodeURIComponent(path.slice(`${routes.receiptsPos}/`.length));
    const nowIso = new Date().toISOString();
    return {
      receiptType: 'pos',
      invoiceId,
      receiptNumber: `INV-MOCK-${invoiceId.slice(0, 6).toUpperCase()}`,
      dateTimeIso: nowIso,
      dateTimeEatFormatted: '2026-11-25 10:30 EAT',
      shopName: 'Demo Company',
      shopPhone: '+251911000001',
      shopTin: null,
      customerId: 'shop-1',
      customerName: 'Kebede Mini Market',
      customerPhone: '+251 911 234 567',
      items: [],
      subtotalSantim: 0,
      subtotalEtb: 0,
      discountSantim: 0,
      discountEtb: 0,
      totalSantim: 0,
      totalEtb: 0,
      tenders: [],
      creditAddedSantim: 0,
      creditAddedEtb: 0,
      invoiceRemainingSantim: 0,
      invoiceRemainingEtb: 0,
      customerOpenBalanceSantim: 126400,
      customerOpenBalanceEtb: 1264,
      textBilingual: 'Demo Receipt',
      textAm: 'የሙከራ ደረሰኝ',
      textEn: 'Demo Receipt',
      escposLines: ['Demo Company', 'Mock POS Receipt'],
    } as T;
  }
  if (path.startsWith(`${routes.receiptsRepayment}/`)) {
    const repaymentId = decodeURIComponent(path.slice(`${routes.receiptsRepayment}/`.length));
    const nowIso = new Date().toISOString();
    return {
      receiptType: 'repayment',
      repaymentId,
      receiptNumber: `RCP-PAY-${repaymentId.slice(0, 8).toUpperCase()}`,
      dateTimeIso: nowIso,
      dateTimeEatFormatted: '2026-11-25 10:30 EAT',
      shopName: 'Demo Company',
      shopPhone: '+251911000001',
      shopTin: null,
      customerId: 'shop-1',
      customerName: 'Kebede Mini Market',
      customerPhone: '+251 911 234 567',
      previousBalanceSantim: 126400,
      previousBalanceEtb: 1264,
      amountPaidSantim: 50000,
      amountPaidEtb: 500,
      remainingBalanceSantim: 76400,
      remainingBalanceEtb: 764,
      paymentMethod: 'cash',
      reference: null,
      evidenceLevel: 'L3',
      notes: null,
      allocations: [],
      textBilingual: 'Demo Repayment Receipt',
      textAm: 'የብድር ክፍያ ደረሰኝ',
      textEn: 'Demo Repayment Receipt',
      escposLines: ['Demo Company', 'CREDIT REPAYMENT RECEIPT'],
    } as T;
  }
  if (path === routes.receiptsLogShare && init?.method === 'POST') {
    const body = init?.body ? JSON.parse(String(init.body)) : {};
    return {
      ok: true,
      eventId: 'mock-share-evt-1',
      receiptType: body.receiptType || 'pos',
      resourceId: body.resourceId || 'mock-res-1',
      channel: body.channel || 'whatsapp',
      language: body.language || 'bilingual',
      isIdempotentReplay: false,
      loggedAt: new Date().toISOString(),
    } as T;
  }

  const pathOnly = path.split('?')[0];
  if (pathOnly.match(/^\/api\/v1\/retailers\/[^/]+\/share-link$/)) {
    const rid = decodeURIComponent(pathOnly.split('/')[4] || 'shop-1');
    const found = shops.find((s) => s.id === rid) || shops[0];
    const sig = 'mock0123456789abcdef0123456789abcdef0123456789abcdef0123456789ab';
    return {
      ok: true,
      retailerId: found.id,
      shopName: found.name,
      sig,
      sharePath: `/#/shop/${found.id}?sig=${sig}`,
      shareUrl: `${window.location.origin}/app/#/shop/${found.id}?sig=${sig}`,
    } as T;
  }
  if (pathOnly === routes.inventorySeedStarterPack && init?.method === 'POST') {
    return {
      ok: true,
      already_populated: false,
      products_created: 5,
      customers_created: 2,
    } as T;
  }
  if (pathOnly === routes.inventoryImportProducts && init?.method === 'POST') {
    return {
      status: 'completed',
      imported_count: 1,
      failed_count: 0,
      errors: [],
    } as T;
  }

  const balanceMatch = pathOnly.match(/^\/api\/v1\/public\/balances\/([^/]+)(?:\/(confirm|dispute))?$/);
  if (balanceMatch) {
    const token = decodeURIComponent(balanceMatch[1]);
    if (balanceMatch[2]) return { ok: true } as T;
    const balance = mockBalances[token];
    if (!balance) throw new Error('Balance link not found.');
    return { ...balance } as T;
  }
  if (path === routes.sales && init?.method === 'POST') return { ok: true } as T;
  if (path.startsWith(`${routes.reviewQueue}/`) && init?.method === 'POST') return { ok: true } as T;
  throw new Error('This mock route is not available.');
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (config.mock) return mockResponse<T>(path, init);
  const isLocalHost = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
  const isSameOriginAllowed = config.baseUrl === '' && (window.location.protocol === 'https:' || isLocalHost);
  const isLocalDev = config.baseUrl.startsWith('http://localhost') || config.baseUrl.startsWith('http://127.0.0.1');
  if (!isSameOriginAllowed && !config.baseUrl.startsWith('https://') && !isLocalDev) {
    throw new Error('Set VITE_API_BASE_URL to an HTTPS API origin (or localhost for development).');
  }

  const token = localStorage.getItem(TOKEN_KEY);
  const authHeader: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  const isFormData = typeof FormData !== 'undefined' && init?.body instanceof FormData;
  const baseHeaders: Record<string, string> = isFormData
    ? { Accept: 'application/json', ...authHeader }
    : { Accept: 'application/json', 'Content-Type': 'application/json', ...authHeader };

  let response: Response;
  try {
    response = await fetch(`${config.baseUrl}${path}`, {
      ...init,
      credentials: 'include',
      headers: { ...baseHeaders, ...init?.headers },
    });
  } catch {
    throw new ApiError(0, 'Could not reach the API. Check your connection and try again.');
  }

  if (response.status === 401) {
    if (path.startsWith(routes.publicBalances)) {
      let detail = 'Invalid or missing balance signature.';
      try {
        const err = await response.json() as { detail?: string };
        if (typeof err.detail === 'string') detail = err.detail;
      } catch { /* ignore */ }
      throw new ApiError(401, detail);
    }
    // Session expired or invalid – clear stored credentials and signal the app.
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    window.dispatchEvent(new CustomEvent('dc:unauthorized'));
    throw new ApiError(401, 'Your session has expired. Please sign in again.');
  }

  if (!response.ok) {
    let errMessage = `The API returned ${response.status}. Try again or contact your administrator.`;
    let parsedErr: unknown = null;
    try {
      const err = await response.json() as { detail?: string | { message?: string }; message?: string };
      parsedErr = err;
      if (typeof err.detail === 'string') {
        errMessage = err.detail;
      } else if (err.detail && typeof err.detail.message === 'string') {
        errMessage = err.detail.message;
      } else if (typeof err.message === 'string') {
        errMessage = err.message;
      }
    } catch { /* ignore non-json error responses */ }
    throw new ApiError(response.status, errMessage, parsedErr);
  }
  try {
    return await response.json() as T;
  } catch {
    throw new Error('The API did not return JSON. The JSON adapter may not be available yet.');
  }
}

export const api = {
  mode: () => config.mock ? 'MOCK' : 'REAL',
  isInventoryEnabled: () => import.meta.env?.VITE_INVENTORY_ENABLED === 'true',

  // ---------------------------------------------------------------------------
  // Auth
  // ---------------------------------------------------------------------------
  isAuthenticated(): boolean {
    return Boolean(localStorage.getItem(TOKEN_KEY));
  },

  getStoredUser(): AuthUser | null {
    try {
      const raw = localStorage.getItem(USER_KEY);
      return raw ? (JSON.parse(raw) as AuthUser) : null;
    } catch {
      return null;
    }
  },

  async login(identifier: string, password: string): Promise<LoginResponse> {
    if (config.mock) {
      await new Promise((r) => window.setTimeout(r, 400));
      const mockUser: AuthUser = { id: 'mock-user', displayName: 'Demo Owner', role: 'owner', tenantId: 'mock-tenant', tenantName: 'Demo Company' };
      const mockToken = 'mock-token-' + Date.now();
      localStorage.setItem(TOKEN_KEY, mockToken);
      localStorage.setItem(USER_KEY, JSON.stringify(mockUser));
      return { ok: true, token: mockToken, user: mockUser };
    }
    // Real mode: use baseUrl but allow http://localhost for dev
    const url = `${config.baseUrl}${routes.authLogin}`;
    let response: Response;
    try {
      response = await fetch(url, {
        method: 'POST',
        credentials: 'include',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: JSON.stringify({ identifier, password }),
      });
    } catch {
      throw new Error('Could not reach the API. Check your connection and try again.');
    }
    if (!response.ok) {
      let detail = `Login failed (${response.status}).`;
      try { const j = await response.json() as { detail?: string }; detail = j.detail ?? detail; } catch { /* ignore */ }
      throw new Error(detail);
    }
    const data = await response.json() as LoginResponse;
    localStorage.setItem(TOKEN_KEY, data.token);
    localStorage.setItem(USER_KEY, JSON.stringify(data.user));
    return data;
  },

  async registerShop(input: {
    shopName: string;
    ownerName: string;
    identifier: string;
    password: string;
    telebirrAccount?: string;
    cbeAccount?: string;
    termsAccepted: boolean;
    termsAcceptedAt: string;
  }): Promise<LoginResponse> {
    const url = `${config.baseUrl}${routes.authRegisterShop}`;
    let response: Response;
    try {
      response = await fetch(url, {
        method: 'POST',
        credentials: 'include',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      });
    } catch {
      throw new Error('Could not reach the API. Check your connection and try again.');
    }
    if (!response.ok) {
      let detail = `Registration failed (${response.status}).`;
      try { const j = await response.json() as { detail?: string }; detail = j.detail ?? detail; } catch { /* ignore */ }
      throw new Error(detail);
    }
    const data = await response.json() as LoginResponse;
    localStorage.setItem(TOKEN_KEY, data.token);
    localStorage.setItem(USER_KEY, JSON.stringify(data.user));
    return data;
  },

  async logout(): Promise<void> {
    try {
      await request<{ ok: boolean }>(routes.authLogout, { method: 'POST' });
    } catch { /* best-effort */ }
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },

  getMe: () => request<LoginResponse>(routes.authMe),

  // ---------------------------------------------------------------------------
  // Data endpoints
  // ---------------------------------------------------------------------------
  getDashboard: () => request<Dashboard>(routes.dashboard),
  getOverdueShops: () => request<Shop[]>(routes.overdue),
  createRetailer: (input: { name: string; phone?: string; creditLimitEtb?: number }) =>
    request<{ ok: boolean; id: string; name: string; phone: string | null; creditLimitEtb: number }>(
      routes.retailers,
      { method: 'POST', body: JSON.stringify(input) }
    ),
  updateRetailerCreditLimit: (retailerId: string, creditLimitEtb: number | null) =>
    request<{ ok: boolean; id: string; name: string; phone: string | null; creditLimitEtb: number }>(
      `${routes.retailers}/${encodeURIComponent(retailerId)}/credit-limit`,
      { method: 'PATCH', body: JSON.stringify({ creditLimitEtb }) }
    ),
  getRetailerShareLink: (retailerId: string) =>
    request<RetailerShareLinkResponse>(`${routes.retailers}/${encodeURIComponent(retailerId)}/share-link`),
  getTeamMembers: () =>
    request<Array<{ id: string; displayName: string; email: string | null; phone: string | null; role: string; isActive: boolean }>>(routes.teamMembers),
  createTeamMember: (input: { displayName: string; identifier: string; password: string; role: string }) =>
    request<{ id: string; displayName: string; email: string | null; phone: string | null; role: string; isActive: boolean }>(
      routes.teamMembers,
      { method: 'POST', body: JSON.stringify(input) }
    ),
  updateTeamMember: (userId: string, input: { isActive?: boolean; role?: string }) =>
    request<{ id: string; displayName: string; email: string | null; phone: string | null; role: string; isActive: boolean }>(
      `${routes.teamMembers}/${encodeURIComponent(userId)}`,
      { method: 'PATCH', body: JSON.stringify(input) }
    ),
  createSale: (input: SaleInput) => request<{ ok: boolean }>(routes.sales, { method: 'POST', body: JSON.stringify(input) }),
  getReviewQueue: () => request<ReviewItem[]>(routes.reviewQueue),
  approveReview: (id: string, confirmDiffering = false) => request<{ ok: boolean }>(`${routes.reviewQueue}/${encodeURIComponent(id)}/approve`, { method: 'POST', body: JSON.stringify({ confirm_differing: confirmDiffering }) }),
  rejectReview: (id: string) => request<{ ok: boolean }>(`${routes.reviewQueue}/${encodeURIComponent(id)}/reject`, { method: 'POST' }),
  getShopBalance: (token: string, sig?: string | null) => {
    const qs = sig ? `?sig=${encodeURIComponent(sig)}` : '';
    return request<Balance>(`${routes.publicBalances}/${encodeURIComponent(token)}${qs}`);
  },
  confirmShopBalance: (token: string, sig?: string | null) => {
    const qs = sig ? `?sig=${encodeURIComponent(sig)}` : '';
    return request<{ ok: boolean }>(`${routes.publicBalances}/${encodeURIComponent(token)}/confirm${qs}`, { method: 'POST' });
  },
  disputeShopBalance: (token: string, reasonCode = 'WRONG_AMOUNT', explanation = 'Buyer reported balance discrepancy', sig?: string | null) => {
    const qs = sig ? `?sig=${encodeURIComponent(sig)}` : '';
    return request<{ ok: boolean }>(`${routes.publicBalances}/${encodeURIComponent(token)}/dispute${qs}`, {
      method: 'POST',
      body: JSON.stringify({ reason_code: reasonCode, explanation }),
    });
  },
  // ---------------------------------------------------------------------------
  // Inventory & Business Intelligence
  // ---------------------------------------------------------------------------
  getInventoryDashboard: () => request<{ kpis: InventoryKPIs }>(routes.inventoryDashboard),
  getInventoryProducts: (search?: string) => request<{ products: ProductItem[] }>(`${routes.inventoryProducts}${search ? `?search=${encodeURIComponent(search)}` : ''}`),
  seedStarterPack: () => request<StarterPackSeedResponse>(routes.inventorySeedStarterPack, { method: 'POST' }),
  importProductsCsv: (file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return request<CsvProductImportResponse>(routes.inventoryImportProducts, { method: 'POST', body: formData });
  },
  createProduct: (input: {
    sku: string;
    name: string;
    barcode?: string;
    selling_price_santim: number;
    cost_price_santim: number;
    initial_stock?: number;
    base_uom?: string;
  }) =>
    request<{
      id: string;
      sku: string;
      barcode: string | null;
      name: string;
      selling_price_santim: number;
      cost_price_santim: number;
      total_on_hand: number;
    }>(routes.inventoryProducts, { method: 'POST', body: JSON.stringify(input) }),
  getReplenishment: () => request<{ recommendations: ReplenishmentItem[]; total_estimated_reorder_cost_santim: number }>(routes.inventoryReplenishment),
  getWarehouses: () => request<{ warehouses: { id: string; code: string; name: string }[] }>(routes.inventoryWarehouses),
  receiveStock: (data: { product_id: string; warehouse_id: string; quantity: number; unit_cost_santim: number; reason?: string }) =>
    request<{ movement_id: string }>(routes.inventoryReceive, { method: 'POST', body: JSON.stringify(data) }),
  getSuppliers: () => request<{ suppliers: SupplierItem[] }>(routes.inventorySuppliers),
  createSupplier: (input: SupplierCreateInput) =>
    request<SupplierItem>(routes.inventorySuppliers, { method: 'POST', body: JSON.stringify(input) }),
  receiveStockBatch: (input: ReceiveBatchInput) =>
    request<ReceiveBatchResponse>(routes.inventoryReceiveBatch, { method: 'POST', body: JSON.stringify(input) }),
  getMarginHealth: (days = 30) =>
    request<MarginHealthReport>(`${routes.inventoryMarginHealth}?days=${encodeURIComponent(String(days))}`),
  // ---------------------------------------------------------------------------
  // Customer Credit Repayments & Insights
  // ---------------------------------------------------------------------------
  recordRepayment: (input: RepaymentInput) =>
    request<RepaymentResponse>(routes.repayments, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  getCreditInsights: (shopId: string) =>
    request<CreditInsights>(`${routes.creditInsights}/${encodeURIComponent(shopId)}/insights`),
  // ---------------------------------------------------------------------------
  // Point of Sale (POS) & Split Payment Tenders
  // ---------------------------------------------------------------------------
  posCheckout: (input: POSCheckoutInput) =>
    request<POSCheckoutResponse>(routes.posCheckout, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  posProductLookup: (code: string) =>
    request<POSProductLookup>(`${routes.posLookup}?code=${encodeURIComponent(code)}`),
  posSmsSalePreview: (smsText: string) =>
    request<{
      amountSantim: number;
      amountEtb: number;
      method: string;
      referenceCode: string;
      payerName: string | null;
      timestamp: string;
      alreadyRecorded: boolean;
      alreadyRecordedAt: string | null;
      suggestions: Array<{
        productId: string;
        sku: string;
        name: string;
        quantity: number;
        unitPriceEtb: number;
        totalEtb: number;
        onHand: number;
      }>;
    }>(routes.posSmsSalePreview, { method: 'POST', body: JSON.stringify({ smsText }) }),
  posShiftSummary: (dateStr?: string) =>
    request<POSShiftSummary>(`${routes.posShiftSummary}${dateStr ? `?date_str=${encodeURIComponent(dateStr)}` : ''}`),
  // ---------------------------------------------------------------------------
  // Cash Expenses & Controlled POS Voids (Module 013)
  // ---------------------------------------------------------------------------
  recordExpense: (input: ExpenseInput) =>
    request<ExpenseRecord>(routes.expenses, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  getExpenses: (dateStr?: string) =>
    request<ExpenseListResponse>(`${routes.expenses}${dateStr ? `?date_str=${encodeURIComponent(dateStr)}` : ''}`),
  voidPosSale: (invoiceId: string, input: POSVoidInput) =>
    request<POSVoidResponse>(`${routes.posSales}/${encodeURIComponent(invoiceId)}/void`, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  // ---------------------------------------------------------------------------
  // End-of-Day Daily Close & AI Briefing
  // ---------------------------------------------------------------------------
  getDailyClosePreview: (shiftDate?: string) =>
    request<DailyClosePreview>(`${routes.dailyClosePreview}${shiftDate ? `?shift_date=${encodeURIComponent(shiftDate)}` : ''}`),
  submitDailyClose: (input: DailyCloseSubmitInput) =>
    request<DailyCloseResult>(routes.dailyCloseSubmit, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  getDailyBriefing: (shiftDate?: string) =>
    request<DailyBriefing>(`${routes.dailyCloseBriefing}${shiftDate ? `?shift_date=${encodeURIComponent(shiftDate)}` : ''}`),
  // ---------------------------------------------------------------------------
  // Digital Payment Verification & Leakage Audit
  // ---------------------------------------------------------------------------
  verifyDigitalReceipt: (input: DigitalVerifyInput) =>
    request<DigitalVerifyResponse>(routes.verifyDigital, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  getUnverifiedPaymentQueue: (asOfDate?: string) =>
    request<UnverifiedPaymentQueueItem[]>(`${routes.unverifiedQueue}${asOfDate ? `?as_of_date=${encodeURIComponent(asOfDate)}` : ''}`),
  getDigitalLeakageAudit: (asOfDate?: string) =>
    request<DigitalLeakageAudit>(`${routes.digitalLeakageAudit}${asOfDate ? `?as_of_date=${encodeURIComponent(asOfDate)}` : ''}`),
  // ---------------------------------------------------------------------------
  // Offline Catalog Synchronization
  // ---------------------------------------------------------------------------
  posCatalogSync: (updatedSince?: string) =>
    request<POSCatalogSyncResponse>(`${routes.posCatalogSync}${updatedSince ? `?updated_since=${encodeURIComponent(updatedSince)}` : ''}`),
  // ---------------------------------------------------------------------------
  // Bilingual Receipt Sharing & Print Audit (Module 007)
  // ---------------------------------------------------------------------------
  getPosReceipt: (invoiceId: string) =>
    request<POSReceiptResponse>(`${routes.receiptsPos}/${encodeURIComponent(invoiceId)}`),
  getRepaymentReceipt: (paymentLineId: string) =>
    request<RepaymentReceiptResponse>(`${routes.receiptsRepayment}/${encodeURIComponent(paymentLineId)}`),
  logReceiptShare: (input: ReceiptLogShareInput) =>
    request<ReceiptLogShareResponse>(routes.receiptsLogShare, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
};
