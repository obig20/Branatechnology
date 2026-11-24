"""
app/api/v1/schemas.py

Pydantic models for the /api/v1 JSON contract.  Field names are camelCase
where the PWA (daily-close-pwa/src/api.ts) expects camelCase.  All money
fields are ETB floats derived from integer santim at the response boundary.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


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

    shopId: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    paymentMethod: str = Field(default="cash", min_length=1, max_length=32)
    idempotencyKey: str = Field(min_length=1, max_length=128)
    reference: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)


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
    creditEtb: float = 0.0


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


class POSProductLookupOut(BaseModel):
    id: str
    sku: str
    barcode: str | None
    name: str
    baseUom: str
    sellingPriceEtb: float
    costPriceEtb: float
    onHand: int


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
    digitalL2VerifiedCount: int
    digitalUnverifiedCount: int
    creditIssuedEtb: float
    creditRepaidEtb: float
    netReceivablesDeltaEtb: float
    grossSalesEtb: float
    isAlreadyClosed: bool
    closedAt: str | None = None
    existingVarianceEtb: float | None = None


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
    creditIssuedEtb: float
    creditRepaidEtb: float
    netReceivablesDeltaEtb: float
    varianceReasonNote: str | None = None
    closedAt: str


class DailyBriefingWhatHappenedOut(BaseModel):
    shiftDate: str
    grossSalesEtb: float
    netCashCollectedEtb: float
    digitalTransfersTotalEtb: float
    creditDeltaEtb: float
    cashVarianceEtb: float
    varianceStatus: str
    salesGrowthVs7dayAvgPct: float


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


class DailyBriefingActionItemOut(BaseModel):
    priority: int
    category: str
    title: str
    description: str
    urgency: str


class DailyBriefingWhatToDoTomorrowOut(BaseModel):
    prioritizedActions: list[DailyBriefingActionItemOut]


class DailyBriefingOut(BaseModel):
    shiftDate: str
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




