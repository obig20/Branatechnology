"""
app/api/v1/schemas.py

Pydantic models for the /api/v1 JSON contract.  Field names are camelCase
where the PWA (daily-close-pwa/src/api.ts) expects camelCase.  All money
fields are ETB floats derived from integer santim at the response boundary.
"""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class OkOut(BaseModel):
    ok: bool = True


class ShopOut(BaseModel):
    id: str
    name: str
    phone: str
    telegram: str
    owed: float
    overdueDays: int
    lastSale: str
    creditLimitEtb: float | None = None


class DashboardOut(BaseModel):
    totalOwed: float
    overdueTotal: float
    paidToday: float
    topOverdue: list[ShopOut]


class SaleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shopId: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    dueInDays: int = Field(ge=0, le=365)


class ReviewItemOut(BaseModel):
    id: str
    shopName: str
    amount: float
    submittedAt: str
    verification: str  # 'verified' | 'unverified'
    receiptPhotoOnFile: bool
    source: str


class ApproveIn(BaseModel):
    """Optional body.  Approving a match whose amounts differ needs an explicit opt-in."""

    model_config = ConfigDict(extra="forbid")

    confirm_differing: bool = False


class BalanceOut(BaseModel):
    shopId: str
    shopName: str
    owed: float
    overdue: float
    updatedAt: str


class DisputeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: str = Field(min_length=1, max_length=40)
    explanation: str = Field(min_length=1, max_length=1000)


# ---------------------------------------------------------------------------
# Auth schemas
# ---------------------------------------------------------------------------

class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class UserOut(BaseModel):
    id: str
    displayName: str
    role: str
    tenantId: str
    tenantName: str


class AuthOut(BaseModel):
    ok: bool = True
    token: str
    user: UserOut


# ---------------------------------------------------------------------------
# Credit Repayment schemas
# ---------------------------------------------------------------------------

class RepaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shopId: str | None = Field(default=None, min_length=1, max_length=64)
    amount: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    paymentMethod: str = Field(default="cash", min_length=1, max_length=32)
    idempotencyKey: str = Field(min_length=1, max_length=128)
    reference: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)
    pendingVerification: bool = False


class InvoiceAllocationOut(BaseModel):
    invoiceId: str
    invoiceNumber: str
    allocatedEtb: float
    remainingEtb: float
    state: str


class RepaymentOut(BaseModel):
    ok: bool = True
    repaymentId: str
    amountEtb: float
    paymentMethod: str
    allocatedInvoices: list[InvoiceAllocationOut]
    customerOutstandingEtb: float
    paymentLineId: str | None = None
    evidenceLevel: str | None = None
    reference: str | None = None


class CreditInsightsOut(BaseModel):
    retailerId: str
    retailerName: str
    totalCreditExtendedEtb: float
    totalRepaidEtb: float
    currentOutstandingEtb: float
    recoveryRatePercent: float
    overdueInvoicesCount: int
    riskTier: str
    nextRecommendedAction: str


# ---------------------------------------------------------------------------
# POS Checkout & Split Payment schemas
# ---------------------------------------------------------------------------

class POSItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productId: str = Field(min_length=1, max_length=64)
    quantity: int = Field(gt=0, le=100_000)
    unitPrice: float | None = Field(default=None, gt=0, le=1_000_000_000)


class POSTenderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paymentMethod: str = Field(min_length=1, max_length=32)
    amount: float = Field(gt=0, le=1_000_000_000)
    reference: str | None = Field(default=None, max_length=255)
    pendingVerification: bool = False


class POSCheckoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotencyKey: str = Field(min_length=1, max_length=128)
    items: list[POSItemIn] = Field(min_length=1, max_length=100)
    tenders: list[POSTenderIn] = Field(min_length=1, max_length=10)
    shopId: str | None = Field(default=None, max_length=64)
    discount: float = Field(default=0.0, ge=0.0, le=1_000_000_000)
    warehouseId: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)


class POSTenderSummaryOut(BaseModel):
    cashEtb: float = 0.0
    telebirrEtb: float = 0.0
    cbeEtb: float = 0.0
    boaEtb: float = 0.0
    creditEtb: float = 0.0


class POSPaymentLineOut(BaseModel):
    paymentLineId: str
    paymentMethod: str
    reference: str | None = None
    evidenceLevel: str
    amountEtb: float


class POSCheckoutOut(BaseModel):
    ok: bool = True
    invoiceId: str
    invoiceNumber: str
    subtotalEtb: float
    discountEtb: float
    totalEtb: float
    tenders: POSTenderSummaryOut
    creditRemainingEtb: float
    itemsCount: int
    isIdempotentReplay: bool = False
    paymentLines: list[POSPaymentLineOut] = Field(default_factory=list)


class POSProductLookupOut(BaseModel):
    id: str
    sku: str
    barcode: str | None
    name: str
    baseUom: str
    sellingPriceEtb: float
    costPriceEtb: float
    onHand: int


class SMSSalePreviewIn(BaseModel):
    smsText: str


class SMSSaleSuggestionOut(BaseModel):
    productId: str
    sku: str
    name: str
    quantity: int
    unitPriceEtb: float
    totalEtb: float
    onHand: int


class SMSSalePreviewOut(BaseModel):
    amountSantim: int
    amountEtb: float
    method: str
    referenceCode: str
    payerName: str | None = None
    timestamp: str
    alreadyRecorded: bool = False
    alreadyRecordedAt: str | None = None
    suggestions: list[SMSSaleSuggestionOut] = Field(default_factory=list)


class POSTenderShareOut(BaseModel):
    paymentMethod: str
    totalEtb: float
    percentageShare: float


class POSTopSKUOut(BaseModel):
    productId: str
    sku: str
    name: str
    unitsSold: int
    revenueEtb: float


class POSStockAlertOut(BaseModel):
    productId: str
    sku: str
    name: str
    onHand: int
    minStockLevel: int
    urgency: str
    recommendation: str


class POSShiftSummaryOut(BaseModel):
    shiftDate: str
    totalSalesEtb: float
    totalTransactions: int
    tenderBreakdown: list[POSTenderShareOut]
    topSellingSkus: list[POSTopSKUOut]
    stockAlerts: list[POSStockAlertOut]


# ---------------------------------------------------------------------------
# Daily Close Reconciliation & AI Variance Briefing Schemas
# ---------------------------------------------------------------------------
class DailyClosePreviewOut(BaseModel):
    shiftDate: str
    expectedCashEtb: float
    expectedTelebirrEtb: float
    expectedCbeEtb: float
    expectedBoaEtb: float = 0.0
    digitalL2VerifiedCount: int
    digitalUnverifiedCount: int
    creditIssuedEtb: float
    creditRepaidEtb: float
    netReceivablesDeltaEtb: float
    grossSalesEtb: float
    isAlreadyClosed: bool
    closedAt: str | None = None
    existingVarianceEtb: float | None = None
    cashInflowsEtb: float = 0.0
    totalExpensesEtb: float = 0.0
    voidedCashRefundsEtb: float = 0.0
    expenseBreakdown: dict[str, float] = Field(default_factory=dict)


class DailyCloseSubmitIn(BaseModel):
    idempotencyKey: str
    shiftDate: str
    countedCashEtb: float
    varianceReasonNote: str | None = None
    allowReopen: bool = False


class DailyCloseResultOut(BaseModel):
    ok: bool = True
    closeoutId: str
    shiftDate: str
    expectedCashEtb: float
    countedCashEtb: float
    cashVarianceEtb: float
    expectedTelebirrEtb: float
    expectedCbeEtb: float
    expectedBoaEtb: float = 0.0
    creditIssuedEtb: float
    creditRepaidEtb: float
    netReceivablesDeltaEtb: float
    varianceReasonNote: str | None = None
    closedAt: str
    totalExpensesEtb: float = 0.0
    voidedCashRefundsEtb: float = 0.0


class ExpenseIn(BaseModel):
    idempotencyKey: str
    amount: float
    category: str
    note: str
    reference: str | None = None
    expenseDate: str | None = None


class ExpenseOut(BaseModel):
    ok: bool = True
    expenseId: str
    shiftDate: str
    amountEtb: float
    amountSantim: int
    category: str
    note: str
    reference: str | None = None
    recordedAt: str
    isIdempotentReplay: bool = False


class ExpenseListOut(BaseModel):
    shiftDate: str
    totalExpensesEtb: float
    totalExpensesSantim: int
    breakdownEtb: dict[str, float]
    expenses: list[ExpenseOut]


class POSVoidIn(BaseModel):
    reason: str
    idempotencyKey: str


class POSVoidOut(BaseModel):
    ok: bool = True
    invoiceId: str
    invoiceNumber: str
    totalEtb: float
    cashRefundEtb: float
    restoredUnits: int
    reason: str
    voidedAt: str
    isIdempotentReplay: bool = False


class DailyBriefingWhatHappenedOut(BaseModel):
    shiftDate: str
    grossSalesEtb: float
    netCashCollectedEtb: float
    digitalTransfersTotalEtb: float
    creditDeltaEtb: float
    cashVarianceEtb: float
    varianceStatus: str
    salesGrowthVs7dayAvgPct: float
    totalCogsEtb: float = 0.0
    grossProfitEtb: float = 0.0
    grossMarginPct: float = 0.0
    totalCogsSantim: int = 0
    grossProfitSantim: int = 0
    cashExpensesEtb: float = 0.0
    netCashFlowEtb: float = 0.0
    voidedSalesCount: int = 0


class DailyBriefingTopSKUOut(BaseModel):
    sku: str
    name: str
    unitsSold: int
    revenueEtb: float


class DailyBriefingWhyItHappenedOut(BaseModel):
    topRevenueSkus: list[DailyBriefingTopSKUOut]
    cashVarianceNarrative: str
    creditExpansionNarrative: str
    tenderMixNarrative: str
    grossMarginNarrative: str = ""
    expenseInsightNarrative: str = ""


class DailyBriefingActionItemOut(BaseModel):
    priority: int
    category: str
    title: str
    description: str
    urgency: str


class MarginCompressionAlertOut(BaseModel):
    productId: str
    sku: str
    name: str
    sellingPriceEtb: float
    sellingPriceSantim: int
    costPriceEtb: float
    costPriceSantim: int
    previousCostSantim: int = 0
    newCostSantim: int = 0
    marginPct: float
    severity: str
    recommendedSellingPriceEtb: float
    recommendedSellingPriceSantim: int
    recommendedAction: str


class BatchHealthAlertOut(BaseModel):
    alertType: str
    productId: str
    sku: str
    name: str
    batchNumber: str | None = None
    expiryDate: str | None = None
    daysRemaining: int | None = None
    quantity: int
    atRiskValueEtb: float
    atRiskValueSantim: int
    urgency: str
    recommendedAction: str


class DailyBriefingWhatToDoTomorrowOut(BaseModel):
    prioritizedActions: list[DailyBriefingActionItemOut]
    marginCompressionAlerts: list[MarginCompressionAlertOut] = []
    batchHealthAlerts: list[BatchHealthAlertOut] = []


class DailyBriefingOut(BaseModel):
    shiftDate: str
    ethiopianDate: str | None = None
    ethiopianDateBilingual: str | None = None
    whatHappened: DailyBriefingWhatHappenedOut
    whyItHappened: DailyBriefingWhyItHappenedOut
    whatToDoTomorrow: DailyBriefingWhatToDoTomorrowOut


class DigitalVerifyIn(BaseModel):
    receiptTextOrReference: str
    paymentLineId: str | None = None
    expectedAmountEtb: float | None = None


class DigitalVerifyOut(BaseModel):
    verificationId: str
    tenantId: str
    paymentLineId: str
    provider: str
    reference: str
    amountEtb: float
    evidenceLevel: str
    isAutoMatched: bool
    payerName: str | None = None
    payerPhone: str | None = None
    verifiedAt: str
    verificationSource: str = "VERIFIED_SMS_SLIP"
    warning: str | None = None


class RetailerCreditLimitIn(BaseModel):
    creditLimitEtb: float | None = None


class ShopRegisterIn(BaseModel):
    shopName: str
    ownerName: str
    identifier: str
    password: str
    telebirrAccount: str | None = None
    cbeAccount: str | None = None
    merchantLegalName: str | None = None
    termsAccepted: bool = Field(
        default=True,
        validation_alias=AliasChoices("termsAccepted", "terms_accepted"),
    )
    termsAcceptedAt: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("termsAcceptedAt", "terms_accepted_at"),
    )


class TeamMemberIn(BaseModel):
    displayName: str
    identifier: str
    password: str
    role: str = "cashier"


class TeamMemberUpdateIn(BaseModel):
    isActive: bool | None = None
    role: str | None = None


class TeamMemberOut(BaseModel):
    id: str
    displayName: str
    email: str | None = None
    phone: str | None = None
    role: str
    isActive: bool


class RetailerCreateIn(BaseModel):
    name: str
    phone: str | None = None
    creditLimitEtb: float | None = None


class RetailerCreateOut(BaseModel):
    ok: bool = True
    id: str
    name: str
    phone: str | None = None
    creditLimitEtb: float = 0.0


class RetailerShareLinkOut(BaseModel):
    ok: bool = True
    retailerId: str
    shopName: str
    sig: str
    sharePath: str
    shareUrl: str


class UnverifiedPaymentQueueItemOut(BaseModel):
    paymentLineId: str
    amountEtb: float
    amountSantim: int
    valueDate: str
    sourceRef: str | None = None
    rawReference: str | None = None
    counterpartyName: str | None = None
    counterpartyAccount: str | None = None
    providerGuess: str
    createdAt: str


class DigitalLeakageAuditOut(BaseModel):
    asOfDate: str | None = None
    totalDigitalVolumeEtb: float
    verifiedDigitalVolumeEtb: float
    unverifiedDigitalVolumeEtb: float
    leakageRiskRatePercent: float
    verifiedCount: int
    unverifiedCount: int
    unverifiedLines: list[UnverifiedPaymentQueueItemOut]


class POSCatalogProductItem(BaseModel):
    id: str
    sku: str
    barcode: str | None = None
    name: str
    retailPriceSantim: int
    retailPriceEtb: float
    costPriceSantim: int
    quantityOnHand: int
    minStockLevel: int
    updatedAt: str


class POSCatalogCustomerItem(BaseModel):
    id: str
    name: str
    phone: str | None = None
    openBalanceSantim: int
    openBalanceEtb: float
    updatedAt: str


class POSCatalogSyncOut(BaseModel):
    products: list[POSCatalogProductItem]
    customers: list[POSCatalogCustomerItem]
    serverTime: str


# ---------------------------------------------------------------------------
# Module 006: Stock Receiving, Suppliers & Margin Health BI Schemas
# ---------------------------------------------------------------------------
class SupplierCreateRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    phone: str | None = Field(default=None, max_length=32)
    tin_number: str | None = Field(
        default=None,
        max_length=32,
        validation_alias=AliasChoices("tin_number", "tinNumber"),
    )
    lead_time_days: int = Field(
        default=7,
        ge=1,
        le=365,
        validation_alias=AliasChoices("lead_time_days", "leadTimeDays"),
    )
    payment_terms_days: int = Field(
        default=0,
        ge=0,
        le=365,
        validation_alias=AliasChoices("payment_terms_days", "paymentTermsDays"),
    )


class SupplierOut(BaseModel):
    id: str
    name: str
    phone: str | None = None
    tin_number: str | None = None
    lead_time_days: int
    payment_terms_days: int
    outstanding_payable_santim: int = 0
    outstanding_payable_etb: float = 0.0


class SuppliersListOut(BaseModel):
    suppliers: list[SupplierOut]


class ReceiveBatchItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productId: str = Field(
        min_length=1,
        max_length=64,
        validation_alias=AliasChoices("productId", "product_id"),
    )
    quantity: int = Field(gt=0, le=1_000_000)
    unitCostEtb: float | None = Field(
        default=None,
        ge=0,
        le=1_000_000_000,
        allow_inf_nan=False,
        validation_alias=AliasChoices("unitCostEtb", "unit_cost_etb"),
    )
    unitCostSantim: int | None = Field(
        default=None,
        ge=0,
        le=100_000_000_000,
        validation_alias=AliasChoices("unitCostSantim", "unit_cost_santim"),
    )
    batchNumber: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("batchNumber", "batch_number"),
    )
    expiryDate: str | None = Field(
        default=None,
        max_length=32,
        validation_alias=AliasChoices("expiryDate", "expiry_date"),
    )


class ReceiveBatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotencyKey: str = Field(
        min_length=1,
        max_length=128,
        validation_alias=AliasChoices("idempotencyKey", "idempotency_key"),
    )
    warehouseId: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("warehouseId", "warehouse_id"),
    )
    supplierId: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("supplierId", "supplier_id"),
    )
    purchaseOrderId: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("purchaseOrderId", "purchase_order_id"),
    )
    paymentStatus: str = Field(
        default="paid_cash",
        max_length=32,
        validation_alias=AliasChoices("paymentStatus", "payment_status"),
    )
    paymentReference: str | None = Field(
        default=None,
        max_length=255,
        validation_alias=AliasChoices("paymentReference", "payment_reference"),
    )
    supplierInvoiceNumber: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("supplierInvoiceNumber", "supplier_invoice_number"),
    )
    costingMethod: str = Field(
        default="wac",
        max_length=16,
        validation_alias=AliasChoices("costingMethod", "costing_method"),
    )
    notes: str | None = Field(default=None, max_length=1000)
    items: list[ReceiveBatchItemIn] = Field(min_length=1, max_length=200)


class ReceiveBatchLineOut(BaseModel):
    productId: str
    sku: str
    name: str
    quantity: int
    unitCostSantim: int
    unitCostEtb: float
    previousCostSantim: int
    newCostSantim: int
    newOnHand: int
    batchNumber: str | None = None
    expiryDate: str | None = None
    movementId: str
    marginPctAfter: float
    marginCompressed: bool


class ReceiveBatchOut(BaseModel):
    ok: bool = True
    receiptId: str
    purchaseOrderId: str | None = None
    warehouseId: str
    supplierId: str | None = None
    paymentStatus: str
    evidenceLevel: str | None = None
    paymentReference: str | None = None
    totalCostSantim: int
    totalCostEtb: float
    supplierPayableSantim: int
    supplierPayableEtb: float
    itemsCount: int
    items: list[ReceiveBatchLineOut]
    marginAlertsTriggered: list[MarginCompressionAlertOut]
    isIdempotentReplay: bool = False
    receivedAt: str


class RecentCostChangeOut(BaseModel):
    productId: str
    sku: str
    name: str
    previousCostSantim: int
    newCostSantim: int
    deltaSantim: int
    receivedAt: str


class MarginHealthOut(BaseModel):
    periodDays: int
    periodRevenueSantim: int
    periodRevenueEtb: float
    periodCogsSantim: int
    periodCogsEtb: float
    periodGrossProfitSantim: int
    periodGrossProfitEtb: float
    periodGrossMarginPercentage: float
    totalStockValueCostSantim: int
    totalStockValueRetailSantim: int
    marginCompressionAlerts: list[MarginCompressionAlertOut]
    nearExpiryAlerts: list[BatchHealthAlertOut]
    overstockAlerts: list[BatchHealthAlertOut]
    recentCostChanges: list[RecentCostChangeOut]


# ---------------------------------------------------------------------------
# Module 007: Bilingual (Amharic & English) Receipt Sharing Schemas
# ---------------------------------------------------------------------------
class POSReceiptLineItemOut(BaseModel):
    productId: str
    sku: str
    name: str
    quantity: int
    uom: str
    unitPriceSantim: int
    unitPriceEtb: float
    subtotalSantim: int
    subtotalEtb: float


class POSReceiptTenderOut(BaseModel):
    method: str
    labelEn: str
    labelAm: str
    amountSantim: int
    amountEtb: float
    reference: str | None = None
    evidenceLevel: str | None = None
    statusLabelEn: str
    statusLabelAm: str


class POSReceiptOut(BaseModel):
    receiptType: Literal["pos"] = "pos"
    invoiceId: str
    receiptNumber: str
    dateTimeIso: str
    dateTimeEatFormatted: str
    shopName: str
    shopPhone: str | None = None
    shopTin: str | None = None
    customerId: str
    customerName: str
    customerPhone: str | None = None
    items: list[POSReceiptLineItemOut]
    subtotalSantim: int
    subtotalEtb: float
    discountSantim: int
    discountEtb: float
    totalSantim: int
    totalEtb: float
    tenders: list[POSReceiptTenderOut]
    creditAddedSantim: int
    creditAddedEtb: float
    invoiceRemainingSantim: int
    invoiceRemainingEtb: float
    customerOpenBalanceSantim: int
    customerOpenBalanceEtb: float
    textBilingual: str
    textAm: str
    textEn: str
    escposLines: list[str]


class RepaymentReceiptAllocationOut(BaseModel):
    invoiceId: str
    invoiceNumber: str
    allocatedSantim: int
    allocatedEtb: float
    remainingSantim: int
    remainingEtb: float
    state: str


class RepaymentReceiptOut(BaseModel):
    receiptType: Literal["repayment"] = "repayment"
    repaymentId: str
    receiptNumber: str
    dateTimeIso: str
    dateTimeEatFormatted: str
    shopName: str
    shopPhone: str | None = None
    shopTin: str | None = None
    customerId: str
    customerName: str
    customerPhone: str | None = None
    previousBalanceSantim: int
    previousBalanceEtb: float
    amountPaidSantim: int
    amountPaidEtb: float
    remainingBalanceSantim: int
    remainingBalanceEtb: float
    paymentMethod: str
    reference: str | None = None
    evidenceLevel: str
    notes: str | None = None
    allocations: list[RepaymentReceiptAllocationOut]
    textBilingual: str
    textAm: str
    textEn: str
    escposLines: list[str]


class ReceiptLogShareIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotencyKey: str = Field(
        min_length=1,
        max_length=128,
        validation_alias=AliasChoices("idempotencyKey", "idempotency_key"),
    )
    receiptType: Literal["pos", "repayment"] = Field(
        validation_alias=AliasChoices("receiptType", "receipt_type"),
    )
    resourceId: str = Field(
        min_length=1,
        max_length=64,
        validation_alias=AliasChoices("resourceId", "resource_id"),
    )
    channel: Literal["whatsapp", "bluetooth_thermal", "copy"]
    language: Literal["en", "am", "bilingual"] = "bilingual"
    recipientPhone: str | None = Field(
        default=None,
        max_length=50,
        validation_alias=AliasChoices("recipientPhone", "recipient_phone"),
    )


class ReceiptLogShareOut(BaseModel):
    ok: bool = True
    eventId: str
    receiptType: str
    resourceId: str
    channel: str
    language: str
    isIdempotentReplay: bool = False
    loggedAt: str





