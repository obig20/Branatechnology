"""
app/api/v1/endpoints.py

Authenticated JSON REST adapter (/api/v1) over the existing domain services.

Invariants (see docs / task brief):
  Rule 1 — money stays integer santim; ETB floats appear only in responses.
  Rule 2 — evidence ladder: L4 can never be verified or approved.
  Rule 3 — set_tenant() is called as soon as a request is authenticated;
           public routes resolve the tenant solely from the signed token.
  Rule 4 — every state change appends an event (the domain functions emit
           invoice.created / retailer.balance_confirmed / retailer.balance_disputed;
           the review routes emit match.api_confirmed / match.api_rejected).
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1 import review
from app.api.v1.deps import ApiPrincipal, api_auth, api_owner, no_store, try_authenticate
from app.api.v1.formatting import etb_to_santim, etb_to_santim_non_negative, format_timestamp, santim_to_etb
from app.api.v1.queries import build_dashboard, build_shop_list, compute_retailer_balance
from app.api.v1.schemas import (
    ApproveIn,
    BalanceOut,
    BatchHealthAlertOut,
    CreditInsightsOut,
    DailyBriefingActionItemOut,
    DailyBriefingOut,
    DailyBriefingTopSKUOut,
    DailyBriefingWhatHappenedOut,
    DailyBriefingWhatToDoTomorrowOut,
    DailyBriefingWhyItHappenedOut,
    DailyClosePreviewOut,
    DailyCloseResultOut,
    DailyCloseSubmitIn,
    DashboardOut,
    DigitalLeakageAuditOut,
    DigitalVerifyIn,
    DigitalVerifyOut,
    DisputeIn,
    ExpenseIn,
    ExpenseListOut,
    ExpenseOut,
    InvoiceAllocationOut,
    MarginCompressionAlertOut,
    MarginHealthOut,
    OkOut,
    POSCatalogCustomerItem,
    POSCatalogProductItem,
    POSCatalogSyncOut,
    POSCheckoutIn,
    POSCheckoutOut,
    POSPaymentLineOut,
    POSProductLookupOut,
    POSVoidIn,
    POSVoidOut,
    SMSSalePreviewIn,
    SMSSalePreviewOut,
    SMSSaleSuggestionOut,
    POSReceiptLineItemOut,
    POSReceiptOut,
    POSReceiptTenderOut,
    POSShiftSummaryOut,
    POSStockAlertOut,
    POSTenderShareOut,
    POSTenderSummaryOut,
    POSTopSKUOut,
    ReceiptLogShareIn,
    ReceiptLogShareOut,
    ReceiveBatchIn,
    ReceiveBatchLineOut,
    ReceiveBatchOut,
    RecentCostChangeOut,
    RepaymentIn,
    RepaymentOut,
    RepaymentReceiptAllocationOut,
    RepaymentReceiptOut,
    RetailerCreateIn,
    RetailerCreateOut,
    RetailerCreditLimitIn,
    RetailerShareLinkOut,
    ReviewItemOut,
    TeamMemberIn,
    TeamMemberOut,
    TeamMemberUpdateIn,
    SaleIn,
    ShopOut,
    SupplierCreateRequestIn,
    SupplierOut,
    SuppliersListOut,
    UnverifiedPaymentQueueItemOut,
)
from app.channels.web.routes import _get_client_ip
from app.kernel.db import get_session
from app.kernel.events import append_event
from app.kernel.auth import AuthError, hash_password, normalize_identifier, validate_signup_password_strength
from app.kernel.models import Product, Retailer, RetailerConfirmationToken, StockLevel, Supplier, User
from app.reports.aging import generate_aging_report
from app.kernel.persistent_rate_limit import RateLimitExceededError, check_persistent_rate_limit
from app.kernel.retailer_confirmation import (
    DisputeReasonCode,
    TokenAlreadyUsedError,
    TokenError,
    TokenExpiredError,
    confirm_retailer_balance,
    create_retailer_confirmation_token,
    dispute_retailer_balance,
    lookup_retailer_scope,
    sign_retailer_balance_link,
    validate_confirmation_token,
    verify_retailer_balance_signature,
)
from app.kernel.credits import (
    DuplicateRepaymentError,
    InvalidRepaymentError,
    RetailerNotFoundError,
    record_credit_repayment,
)
from app.kernel.expenses import (
    ExpensePermissionError,
    ExpenseValidationError,
    list_cash_expenses,
    record_cash_expense,
)
from app.kernel.pos import (
    DuplicatePOSReferenceError,
    POSCreditLimitError,
    POSItemInput,
    POSPermissionError,
    POSTenderInput,
    POSValidationError,
    execute_pos_checkout,
    preview_sms_sale,
    void_pos_sale,
)
from app.inventory.analytics import compute_inventory_margin_health
from app.inventory.exceptions import (
    InsufficientStockError,
    ProductNotFoundError,
    PurchaseOrderNotFoundError,
    SupplierNotFoundError,
    WarehouseNotFoundError,
)
from app.inventory.service import (
    ReceiveBatchItemInput,
    assert_stock_modify_role,
    create_supplier,
    get_product_by_barcode,
    get_product_by_sku,
    get_supplier_payables_map,
    get_total_stock_on_hand,
    list_suppliers,
    receive_stock_batch,
)
from app.reports.credit_insights import compute_credit_insights
from app.reports.pos_shift_intelligence import compute_pos_shift_intelligence
from app.reports.daily_close_briefing import compute_daily_close_briefing
from app.kernel.daily_close import (
    DailyCloseAlreadyCompletedError,
    DailyCloseValidationError,
    DailyCloseVarianceApprovalRequiredError,
    get_daily_close_preview,
    submit_daily_close,
)
from app.kernel.digital_verification import (
    DuplicatePaymentReferenceError,
    InvalidReceiptError,
    PaymentLineNotFoundError,
    verify_and_record_digital_receipt,
)
from app.kernel.receipts import (
    InvalidReceiptShareError,
    ReceiptNotFoundError,
    build_pos_receipt,
    build_repayment_receipt,
    log_receipt_share,
)
from app.reports.digital_leakage_audit import compute_digital_leakage_audit
from app.kernel.sales import DuplicateInvoiceError, InvalidSaleError, record_credit_sale
from app.kernel.tenant import set_tenant
from app.settings import settings

router = APIRouter(prefix="/api/v1", tags=["api-v1"], dependencies=[Depends(no_store)])

_INVOICE_NUMBER_ATTEMPTS = 5
_PUBLIC_RATE_LIMIT = 15  # requests per window, per client IP
_PUBLIC_RATE_WINDOW_SECONDS = 60


def _parse_uuid(value: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Invalid {what}.")


# ---------------------------------------------------------------------------
# A. Dashboard
# ---------------------------------------------------------------------------
@router.get("/dashboard/today", response_model=DashboardOut)
def dashboard_today(
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    set_tenant(session, principal.tenant.id)
    return build_dashboard(session, principal.tenant.id, datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# B. Shops (all retailers, overdue first)
# ---------------------------------------------------------------------------
@router.get("/shops/overdue", response_model=list[ShopOut])
def shops_overdue(
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    set_tenant(session, principal.tenant.id)
    return build_shop_list(session, principal.tenant.id, datetime.now(timezone.utc))


@router.post("/retailers", response_model=RetailerCreateOut, status_code=status.HTTP_201_CREATED)
def create_retailer_endpoint(
    body: RetailerCreateIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Register a new customer/retailer shop with optional Ethiopian phone & credit limit."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    clean_name = body.name.strip()
    if not clean_name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Customer name is required.")

    clean_phone: str | None = None
    if body.phone and body.phone.strip():
        digits = "".join(ch for ch in body.phone.strip() if ch.isdigit() or ch == "+")
        if digits.startswith("09") or digits.startswith("07"):
            clean_phone = "+251" + digits[1:]
        elif digits.startswith("251") and not digits.startswith("+"):
            clean_phone = "+" + digits
        else:
            clean_phone = digits

    credit_limit_santim: int | None = None
    if body.creditLimitEtb is not None and body.creditLimitEtb >= 0:
        try:
            credit_limit_santim = etb_to_santim(body.creditLimitEtb) if body.creditLimitEtb > 0 else 0
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    now_utc = datetime.now(timezone.utc)
    retailer = Retailer(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        name=clean_name,
        phone=clean_phone,
        credit_limit_santim=credit_limit_santim,
        created_at=now_utc,
    )
    session.add(retailer)
    session.flush()

    append_event(
        session,
        tenant_id=tenant.id,
        event_type="retailer.created",
        aggregate_type="retailer",
        aggregate_id=retailer.id,
        actor_id=user.id,
        payload={
            "retailer_id": str(retailer.id),
            "name": clean_name,
            "phone": clean_phone,
            "credit_limit_santim": credit_limit_santim,
        },
    )
    session.commit()

    return RetailerCreateOut(
        ok=True,
        id=str(retailer.id),
        name=retailer.name,
        phone=retailer.phone,
        creditLimitEtb=santim_to_etb(credit_limit_santim) if credit_limit_santim is not None else 0.0,
    )


@router.patch("/retailers/{retailer_id}/credit-limit", response_model=RetailerCreateOut)
def update_retailer_credit_limit(
    retailer_id: str,
    body: RetailerCreditLimitIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Owner/Manager-only endpoint to set or remove a customer's custom credit limit."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    if user.role.lower() not in ("owner", "manager", "admin"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Only Owner or Manager can update customer credit limits.",
        )

    rid = _parse_uuid(retailer_id, "retailer_id")
    retailer = session.execute(
        select(Retailer).where(Retailer.id == rid, Retailer.tenant_id == tenant.id)
    ).scalar_one_or_none()
    if not retailer:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    limit_santim: int | None = None
    if body.creditLimitEtb is not None:
        if body.creditLimitEtb < 0:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Credit limit cannot be negative.")
        limit_santim = etb_to_santim(body.creditLimitEtb) if body.creditLimitEtb > 0 else 0

    retailer.credit_limit_santim = limit_santim
    append_event(
        session,
        tenant_id=tenant.id,
        event_type="retailer.credit_limit_updated",
        aggregate_type="retailer",
        aggregate_id=retailer.id,
        actor_id=user.id,
        payload={"retailer_id": str(retailer.id), "credit_limit_santim": limit_santim},
    )
    session.commit()

    return RetailerCreateOut(
        ok=True,
        id=str(retailer.id),
        name=retailer.name,
        phone=retailer.phone,
        creditLimitEtb=santim_to_etb(limit_santim) if limit_santim is not None else 0.0,
    )


@router.get("/retailers/{retailer_id}/share-link", response_model=RetailerShareLinkOut)
def get_retailer_share_link(
    retailer_id: str,
    request: Request,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Generate an HMAC-SHA256 signed public balance confirmation link (`/#/shop/{retailer_id}?sig=...`)."""
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    rid = _parse_uuid(retailer_id, "retailer_id")
    retailer = session.execute(
        select(Retailer).where(Retailer.id == rid, Retailer.tenant_id == tenant.id)
    ).scalar_one_or_none()
    if retailer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    sig = sign_retailer_balance_link(
        retailer_id=retailer.id,
        tenant_id=tenant.id,
        secret_key=settings.secret_key,
    )
    share_path = f"/#/shop/{retailer.id}?sig={sig}"

    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    allowed_origins = {o.rstrip("/") for o in settings.cors_allowed_origins}
    if origin and origin in allowed_origins:
        app_base = f"{origin}/app"
    else:
        xf_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
        xf_proto = (request.headers.get("x-forwarded-proto") or "https").split(",")[0].strip()
        forwarded_origin = f"{xf_proto}://{xf_host}".rstrip("/") if xf_host else ""
        if forwarded_origin and forwarded_origin in allowed_origins:
            app_base = f"{forwarded_origin}/app"
        else:
            app_base = f"{str(request.base_url).rstrip('/')}/app"

    return RetailerShareLinkOut(
        ok=True,
        retailerId=str(retailer.id),
        shopName=retailer.name,
        sig=sig,
        sharePath=share_path,
        shareUrl=f"{app_base}{share_path}",
    )


@router.get("/team/members", response_model=list[TeamMemberOut])
def list_team_members(
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Owner/Manager-only: list staff accounts in the current shop."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)
    if user.role.lower() not in ("owner", "manager", "admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only Owner or Manager can view team members.")

    users = session.execute(
        select(User).where(User.tenant_id == tenant.id).order_by(User.created_at.asc())
    ).scalars().all()
    return [
        TeamMemberOut(
            id=str(u.id),
            displayName=u.display_name,
            email=u.email,
            phone=u.phone,
            role=u.role,
            isActive=u.is_active,
        )
        for u in users
    ]


@router.post("/team/members", response_model=TeamMemberOut, status_code=status.HTTP_201_CREATED)
def create_team_member(
    body: TeamMemberIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Owner-only: onboard a Cashier, Storekeeper, or Manager for the current shop."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)
    if user.role.lower() not in ("owner", "admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only Shop Owner can add staff accounts.")

    role_clean = body.role.strip().lower()
    if role_clean not in ("cashier", "storekeeper", "manager"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Role must be cashier, storekeeper, or manager.")

    normalized = normalize_identifier(body.identifier)
    name_clean = body.displayName.strip()
    if not name_clean or not normalized:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Display name and email/phone are required.")

    if session.bind and session.bind.dialect.name == "postgresql":
        existing = session.execute(
            text("SELECT id FROM lookup_user_by_identifier(:ident)"),
            {"ident": normalized},
        ).first()
    else:
        existing = session.execute(
            select(User.id).where(
                or_(func.lower(User.email) == normalized, User.phone == normalized)
            )
        ).first()
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="An account with this email or phone already exists.")

    try:
        validate_signup_password_strength(body.password)
        pwd_hash = hash_password(body.password)
    except (AuthError, ValueError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    is_email = "@" in normalized
    member = User(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        role=role_clean,
        display_name=name_clean,
        email=normalized if is_email else None,
        phone=None if is_email else normalized,
        password_hash=pwd_hash,
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    session.add(member)
    session.flush()

    append_event(
        session,
        tenant_id=tenant.id,
        event_type="team.member_created",
        aggregate_type="user",
        aggregate_id=member.id,
        actor_id=user.id,
        payload={"member_id": str(member.id), "role": role_clean, "identifier": normalized},
    )
    session.commit()

    return TeamMemberOut(
        id=str(member.id),
        displayName=member.display_name,
        email=member.email,
        phone=member.phone,
        role=member.role,
        isActive=member.is_active,
    )


@router.patch("/team/members/{user_id}", response_model=TeamMemberOut)
def update_team_member(
    user_id: str,
    body: TeamMemberUpdateIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Owner-only: activate/deactivate staff or update role."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)
    if user.role.lower() not in ("owner", "admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only Shop Owner can update staff accounts.")

    uid = _parse_uuid(user_id, "user_id")
    member = session.execute(
        select(User).where(User.id == uid, User.tenant_id == tenant.id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Team member not found.")

    if body.isActive is not None:
        if member.id == user.id and not body.isActive:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Cannot deactivate your own owner account.")
        member.is_active = body.isActive
    if body.role is not None:
        role_clean = body.role.strip().lower()
        if role_clean not in ("cashier", "storekeeper", "manager", "owner"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid role.")
        member.role = role_clean

    append_event(
        session,
        tenant_id=tenant.id,
        event_type="team.member_updated",
        aggregate_type="user",
        aggregate_id=member.id,
        actor_id=user.id,
        payload={"member_id": str(member.id), "is_active": member.is_active, "role": member.role},
    )
    session.commit()

    return TeamMemberOut(
        id=str(member.id),
        displayName=member.display_name,
        email=member.email,
        phone=member.phone,
        role=member.role,
        isActive=member.is_active,
    )


# ---------------------------------------------------------------------------
# C. Record a credit sale
# ---------------------------------------------------------------------------
@router.post("/sales", response_model=OkOut)
def create_sale(
    body: SaleIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    retailer_id = _parse_uuid(body.shopId, "shopId")
    try:
        amount_santim = etb_to_santim(body.amount)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    shop = session.execute(
        select(Retailer.id).where(Retailer.id == retailer_id, Retailer.tenant_id == tenant.id)
    ).scalar_one_or_none()
    if shop is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Shop not found.")

    today = datetime.now(timezone.utc).date()
    due_date = today + timedelta(days=body.dueInDays)

    for attempt in range(_INVOICE_NUMBER_ATTEMPTS):
        invoice_number = f"INV-{today:%y%m%d}-{secrets.token_hex(3).upper()}"
        try:
            record_credit_sale(  # emits the append-only invoice.created event
                session,
                tenant_id=tenant.id,
                user_id=user.id,
                invoice_number=invoice_number,
                retailer_id=retailer_id,
                amount_santim=amount_santim,
                issued_date=today,
                due_date=due_date,
            )
            break
        except DuplicateInvoiceError:
            if attempt == _INVOICE_NUMBER_ATTEMPTS - 1:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    detail="Could not allocate a unique invoice number. Please try again.",
                )
        except (InvalidSaleError, ValueError, TypeError) as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Invalid sale: {exc}")

    session.commit()
    return OkOut()


# ---------------------------------------------------------------------------
# D / E / F. Review queue
# ---------------------------------------------------------------------------
@router.get("/review-queue", response_model=list[ReviewItemOut])
def review_queue(
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    set_tenant(session, principal.tenant.id)
    return review.list_review_items(session, principal.tenant.id, datetime.now(timezone.utc))


@router.post("/review-queue/{item_id}/approve", response_model=OkOut)
def approve_review_item(
    item_id: str,
    body: ApproveIn | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_owner),
):
    set_tenant(session, principal.tenant.id)
    review.approve_item(
        session,
        tenant=principal.tenant,
        user=principal.user,
        item_id=_parse_uuid(item_id, "review item id"),
        confirm_differing=bool(body and body.confirm_differing),
    )
    session.commit()
    return OkOut()


@router.post("/review-queue/{item_id}/reject", response_model=OkOut)
def reject_review_item(
    item_id: str,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_owner),
):
    set_tenant(session, principal.tenant.id)
    review.reject_item(
        session,
        tenant=principal.tenant,
        user=principal.user,
        item_id=_parse_uuid(item_id, "review item id"),
    )
    session.commit()
    return OkOut()


# ---------------------------------------------------------------------------
# G. Public balance confirmation (no login; rate-limited by client IP)
# ---------------------------------------------------------------------------
def _public_rate_limit(request: Request, session: Session) -> None:
    client_ip = _get_client_ip(request)
    try:
        check_persistent_rate_limit(
            session,
            key=f"api_public:ip:{client_ip}",
            max_requests=_PUBLIC_RATE_LIMIT,
            window_seconds=_PUBLIC_RATE_WINDOW_SECONDS,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(_PUBLIC_RATE_WINDOW_SECONDS)},
        )
    # Persist the attempt now so invalid-token requests still count toward the limit.
    session.commit()


def _token_http_error(exc: TokenError) -> HTTPException:
    if isinstance(exc, TokenExpiredError):
        return HTTPException(status.HTTP_410_GONE, detail=str(exc))
    if isinstance(exc, TokenAlreadyUsedError):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Balance link not found.")


def _resolve_uuid_retailer(
    session: Session,
    raw_token: str,
    *,
    request: Request | None,
    sig: str | None,
) -> tuple[uuid.UUID, Retailer]:
    """
    Resolve a retailer UUID via either a valid HMAC-SHA256 `?sig=` query token
    (public WhatsApp link) or an authenticated session (in-app preview).
    Rejects missing/invalid signatures uniformly to prevent IDOR enumeration.
    """
    retailer_id = uuid.UUID(raw_token)
    if sig is not None:
        scoped = lookup_retailer_scope(session, retailer_id=retailer_id)
        candidate_tenant = scoped[1] if scoped is not None else uuid.UUID(int=0)
        sig_valid = verify_retailer_balance_signature(
            retailer_id=retailer_id,
            tenant_id=candidate_tenant,
            signature=sig,
            secret_key=settings.secret_key,
        )
        if scoped is None or not sig_valid:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                detail="Invalid statement signature.",
            )
        tenant_id = scoped[1]
        set_tenant(session, tenant_id)
        retailer = session.execute(
            select(Retailer).where(Retailer.id == retailer_id, Retailer.tenant_id == tenant_id)
        ).scalar_one_or_none()
        if retailer is None:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                detail="Invalid statement signature.",
            )
        return tenant_id, retailer

    principal = try_authenticate(request, session) if request else None
    if principal is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Balance link not found.")
    tenant_id = principal.tenant.id
    set_tenant(session, tenant_id)
    retailer = session.execute(
        select(Retailer).where(Retailer.id == retailer_id, Retailer.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if retailer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Balance link not found.")
    return tenant_id, retailer


def _resolve_token_for_update(
    session: Session,
    raw_token: str,
    request: Request | None = None,
    sig: str | None = None,
):
    """Validate the token (establishes tenant context), then lock it against concurrent use."""
    if _looks_like_uuid(raw_token):
        tenant_id, retailer = _resolve_uuid_retailer(
            session, raw_token, request=request, sig=sig
        )
        retailer_id = retailer.id
        now = datetime.now(timezone.utc)
        token_rec = session.execute(
            select(RetailerConfirmationToken).where(
                RetailerConfirmationToken.retailer_id == retailer_id,
                RetailerConfirmationToken.tenant_id == tenant_id,
                RetailerConfirmationToken.used_at.is_(None),
                RetailerConfirmationToken.expires_at > now,
            ).order_by(RetailerConfirmationToken.expires_at.desc())
        ).scalars().first()
        if token_rec is None:
            token_rec, _ = create_retailer_confirmation_token(session, tenant_id=tenant_id, retailer_id=retailer_id)
        session.refresh(token_rec, with_for_update=True)
        return token_rec, retailer

    try:
        token_rec, retailer, _ = validate_confirmation_token(session, raw_token=raw_token)
    except TokenError as exc:
        raise _token_http_error(exc)
    set_tenant(session, token_rec.tenant_id)
    session.refresh(token_rec, with_for_update=True)
    if token_rec.used_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This confirmation link was already completed.")
    return token_rec, retailer


def _looks_like_uuid(value: str) -> bool:
    if len(value) not in (32, 36):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


@router.get("/public/balances/{raw_token}", response_model=BalanceOut)
def public_balance(
    raw_token: str,
    request: Request,
    sig: str | None = Query(None),
    session: Session = Depends(get_session),
):
    _public_rate_limit(request, session)
    now = datetime.now(timezone.utc)

    if _looks_like_uuid(raw_token):
        tenant_id, retailer = _resolve_uuid_retailer(
            session, raw_token, request=request, sig=sig
        )
    else:
        try:
            token_rec, retailer, _ = validate_confirmation_token(session, raw_token=raw_token)
        except TokenError as exc:
            raise _token_http_error(exc)
        tenant_id = token_rec.tenant_id
        set_tenant(session, tenant_id)

    owed, overdue = compute_retailer_balance(
        session, tenant_id=tenant_id, retailer_id=retailer.id, as_of=now.date()
    )
    return BalanceOut(
        shopId=str(retailer.id),
        shopName=retailer.name,
        owed=santim_to_etb(owed),
        overdue=santim_to_etb(overdue),
        updatedAt=format_timestamp(now, now),
    )


@router.post("/public/balances/{raw_token}/confirm", response_model=OkOut)
def public_confirm_balance(
    raw_token: str,
    request: Request,
    sig: str | None = Query(None),
    session: Session = Depends(get_session),
):
    _public_rate_limit(request, session)
    token_rec, _retailer = _resolve_token_for_update(session, raw_token, request=request, sig=sig)

    # Rule 2: no explicit payment details are accepted here, so confirming a balance
    # can never create payment evidence — it only records the confirmation event.
    confirm_retailer_balance(session, token_record=token_rec, explicit_payments=None)
    session.commit()
    return OkOut()


@router.post("/public/balances/{raw_token}/dispute", response_model=OkOut)
def public_dispute_balance(
    raw_token: str,
    request: Request,
    sig: str | None = Query(None),
    body: DisputeIn | None = None,
    session: Session = Depends(get_session),
):
    _public_rate_limit(request, session)

    if body is not None:
        try:
            reason = DisputeReasonCode(body.reason_code.strip().upper())
        except ValueError:
            allowed = ", ".join(c.value for c in DisputeReasonCode)
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"reason_code must be one of: {allowed}.",
            )
        explanation = body.explanation.strip()
        if not explanation:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="explanation is required.")
    else:
        reason = DisputeReasonCode.WRONG_AMOUNT
        explanation = "Customer reported balance discrepancy via portal"

    token_rec, _retailer = _resolve_token_for_update(session, raw_token, request=request, sig=sig)
    try:
        dispute_retailer_balance(
            session,
            token_record=token_rec,
            reason_code=reason.value,
            explanation=explanation,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    session.commit()
    return OkOut()


# ---------------------------------------------------------------------------
# G. Customer Credit Repayments & BI Insights
# ---------------------------------------------------------------------------
def _execute_repayment(
    session: Session,
    principal: ApiPrincipal,
    *,
    shop_id_raw: str,
    body: RepaymentIn,
) -> RepaymentOut:
    """Shared credit repayment execution helper enforcing RLS and idempotency."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    retailer_id = _parse_uuid(shop_id_raw, "shopId")
    try:
        amount_santim = etb_to_santim(body.amount)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    try:
        result = record_credit_repayment(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            retailer_id=retailer_id,
            amount_santim=amount_santim,
            payment_method=body.paymentMethod,
            idempotency_key=body.idempotencyKey,
            reference=body.reference,
            notes=body.notes,
            pending_verification=body.pendingVerification,
        )
    except DuplicatePaymentReferenceError as exc:
        session.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    except DuplicateRepaymentError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    except RetailerNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (InvalidRepaymentError, ValueError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    session.commit()

    return RepaymentOut(
        ok=True,
        repaymentId=str(result.repayment_id),
        amountEtb=santim_to_etb(result.amount_santim),
        paymentMethod=result.payment_method,
        allocatedInvoices=[
            InvoiceAllocationOut(
                invoiceId=str(a.invoice_id),
                invoiceNumber=a.invoice_number,
                allocatedEtb=santim_to_etb(a.allocated_santim),
                remainingEtb=santim_to_etb(a.remaining_santim),
                state=a.state,
            )
            for a in result.allocations
        ],
        customerOutstandingEtb=santim_to_etb(result.total_customer_outstanding_santim),
        paymentLineId=str(result.repayment_id),
        evidenceLevel=result.evidence_level,
        reference=result.reference,
    )


@router.post("/credits/repayments", response_model=RepaymentOut)
def create_repayment(
    body: RepaymentIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Record an in-person customer credit repayment.
    Applies payment across open invoices in FIFO order and updates customer balance.
    """
    if not body.shopId:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="shopId is required")
    return _execute_repayment(session, principal, shop_id_raw=body.shopId, body=body)


@router.post("/credits/{shop_id}/repayments", response_model=RepaymentOut)
def create_repayment_for_customer(
    shop_id: str,
    body: RepaymentIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Record an in-person customer credit repayment scoped by customer/shop path ID.
    Applies payment across open invoices in FIFO order and updates customer balance.
    """
    if body.shopId is not None and body.shopId != shop_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="shopId mismatch between path parameter and request body",
        )
    return _execute_repayment(session, principal, shop_id_raw=shop_id, body=body)


@router.get("/credits/{shop_id}/insights", response_model=CreditInsightsOut)
def get_credit_insights(
    shop_id: str,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Read-only Business Intelligence credit insight for a specific customer.
    Returns recovery rate, overdue count, risk tier, and recommended merchant action.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    retailer_id = _parse_uuid(shop_id, "shopId")
    try:
        insights = compute_credit_insights(session, tenant_id=tenant.id, retailer_id=retailer_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))

    return CreditInsightsOut(
        retailerId=str(insights.retailer_id),
        retailerName=insights.retailer_name,
        totalCreditExtendedEtb=insights.total_credit_extended_etb,
        totalRepaidEtb=insights.total_repaid_etb,
        currentOutstandingEtb=insights.current_outstanding_etb,
        recoveryRatePercent=insights.recovery_rate_percent,
        overdueInvoicesCount=insights.overdue_invoices_count,
        riskTier=insights.risk_tier,
        nextRecommendedAction=insights.next_recommended_action,
    )


# ---------------------------------------------------------------------------
# H. Point of Sale (POS) Checkout, Barcode Lookup & Shift BI
# ---------------------------------------------------------------------------
@router.post("/expenses", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def record_expense_endpoint(
    body: ExpenseIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Record a daily petty cash expense outflow in integer santim."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    try:
        amount_santim = etb_to_santim(body.amount)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    target_date = None
    if body.expenseDate:
        try:
            target_date = datetime.strptime(body.expenseDate.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid expenseDate. Expected YYYY-MM-DD.")

    try:
        res = record_cash_expense(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            user_role=user.role,
            idempotency_key=body.idempotencyKey,
            amount_santim=amount_santim,
            category=body.category,
            note=body.note,
            reference=body.reference,
            expense_date=target_date,
        )
        session.commit()
    except ExpensePermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ExpenseValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    return ExpenseOut(
        ok=True,
        expenseId=str(res.expense_id),
        shiftDate=res.shift_date.isoformat(),
        amountEtb=res.amount_etb,
        amountSantim=res.amount_santim,
        category=res.category,
        note=res.note,
        reference=res.reference,
        recordedAt=res.recorded_at.isoformat(),
        isIdempotentReplay=res.is_idempotent_replay,
    )


@router.get("/expenses", response_model=ExpenseListOut)
def list_expenses_endpoint(
    date_str: str | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """List cash expenses for a given date (defaults to today UTC)."""
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    target_date = datetime.now(timezone.utc).date()
    if date_str:
        try:
            target_date = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date_str. Expected YYYY-MM-DD.")

    items, total_santim, breakdown = list_cash_expenses(session, tenant_id=tenant.id, shift_date=target_date)
    return ExpenseListOut(
        shiftDate=target_date.isoformat(),
        totalExpensesEtb=santim_to_etb(total_santim),
        totalExpensesSantim=total_santim,
        breakdownEtb={k: santim_to_etb(v) for k, v in breakdown.items()},
        expenses=[
            ExpenseOut(
                ok=True,
                expenseId=str(it.expense_id),
                shiftDate=it.shift_date.isoformat(),
                amountEtb=it.amount_etb,
                amountSantim=it.amount_santim,
                category=it.category,
                note=it.note,
                reference=it.reference,
                recordedAt=it.recorded_at.isoformat(),
                isIdempotentReplay=False,
            )
            for it in items
        ],
    )


@router.post("/pos/sales/{invoice_id}/void", response_model=POSVoidOut)
def void_pos_sale_endpoint(
    invoice_id: str,
    body: POSVoidIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Owner/Manager-only controlled POS sale void with atomic stock restoration."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    inv_uuid = _parse_uuid(invoice_id, "invoice_id")
    try:
        res = void_pos_sale(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            user_role=user.role,
            invoice_id=inv_uuid,
            reason=body.reason,
            idempotency_key=body.idempotencyKey,
        )
        session.commit()
    except POSPermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))
    except POSValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    return POSVoidOut(
        ok=True,
        invoiceId=str(res.invoice_id),
        invoiceNumber=res.invoice_number,
        totalEtb=santim_to_etb(res.total_santim),
        cashRefundEtb=santim_to_etb(res.cash_refund_santim),
        restoredUnits=res.restored_units,
        reason=res.reason,
        voidedAt=res.voided_at.isoformat(),
        isIdempotentReplay=res.is_idempotent_replay,
    )


@router.post("/pos/checkout", response_model=POSCheckoutOut)
def pos_checkout(
    body: POSCheckoutIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Atomic POS checkout supporting barcode items, split payment tenders,
    and automatic inventory stock deduction.
    """
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    # Convert items
    domain_items: list[POSItemInput] = []
    for it in body.items:
        prod_id = _parse_uuid(it.productId, "productId")
        unit_price_santim = etb_to_santim(it.unitPrice) if it.unitPrice is not None else None
        domain_items.append(
            POSItemInput(
                product_id=prod_id,
                quantity=it.quantity,
                unit_price_santim=unit_price_santim,
            )
        )

    # Convert tenders
    domain_tenders: list[POSTenderInput] = []
    for t in body.tenders:
        amt_santim = etb_to_santim(t.amount)
        domain_tenders.append(
            POSTenderInput(
                payment_method=t.paymentMethod,
                amount_santim=amt_santim,
                reference=t.reference,
                pending_verification=t.pendingVerification,
            )
        )

    # Retailer and warehouse UUIDs
    retailer_uuid = _parse_uuid(body.shopId, "shopId") if body.shopId else None
    warehouse_uuid = _parse_uuid(body.warehouseId, "warehouseId") if body.warehouseId else None
    discount_santim = etb_to_santim(body.discount) if body.discount > 0 else 0

    try:
        result = execute_pos_checkout(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            user_role=user.role,
            idempotency_key=body.idempotencyKey,
            items=domain_items,
            tenders=domain_tenders,
            retailer_id=retailer_uuid,
            discount_santim=discount_santim,
            warehouse_id=warehouse_uuid,
            notes=body.notes,
        )
    except POSValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except (POSPermissionError, POSCreditLimitError) as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))
    except InsufficientStockError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    except DuplicatePOSReferenceError as exc:
        session.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    except ProductNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    session.commit()

    return POSCheckoutOut(
        ok=True,
        invoiceId=str(result.invoice_id),
        invoiceNumber=result.invoice_number,
        subtotalEtb=santim_to_etb(result.subtotal_santim),
        discountEtb=santim_to_etb(result.discount_santim),
        totalEtb=santim_to_etb(result.total_santim),
        tenders=POSTenderSummaryOut(
            cashEtb=santim_to_etb(result.tenders.cash_santim),
            telebirrEtb=santim_to_etb(result.tenders.telebirr_santim),
            cbeEtb=santim_to_etb(result.tenders.cbe_santim),
            boaEtb=santim_to_etb(result.tenders.boa_santim),
            creditEtb=santim_to_etb(result.tenders.credit_santim),
        ),
        creditRemainingEtb=santim_to_etb(result.credit_remaining_santim),
        itemsCount=result.items_count,
        isIdempotentReplay=result.is_idempotent_replay,
        paymentLines=[
            POSPaymentLineOut(
                paymentLineId=str(pl.payment_line_id),
                paymentMethod=pl.payment_method,
                reference=pl.reference,
                evidenceLevel=pl.evidence_level,
                amountEtb=santim_to_etb(pl.amount_santim),
            )
            for pl in result.payment_lines
        ],
    )


@router.post("/pos/sms-sale-preview", response_model=SMSSalePreviewOut)
def pos_sms_sale_preview(
    body: SMSSalePreviewIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Read-only helper that parses a Telebirr/CBE SMS, checks for duplicate reference reuse,
    and returns exact-match single-SKU quantity suggestions.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)
    try:
        res = preview_sms_sale(session, tenant_id=tenant.id, sms_text=body.smsText)
    except (InvalidReceiptError, POSValidationError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    return SMSSalePreviewOut(
        amountSantim=res.amount_santim,
        amountEtb=santim_to_etb(res.amount_santim),
        method=res.method,
        referenceCode=res.reference_code,
        payerName=res.payer_name,
        timestamp=res.timestamp,
        alreadyRecorded=res.already_recorded,
        alreadyRecordedAt=res.already_recorded_at,
        suggestions=[
            SMSSaleSuggestionOut(
                productId=str(s.product_id),
                sku=s.sku,
                name=s.name,
                quantity=s.quantity,
                unitPriceEtb=santim_to_etb(s.unit_price_santim),
                totalEtb=santim_to_etb(s.total_santim),
                onHand=s.on_hand,
            )
            for s in res.suggestions
        ],
    )


@router.get("/pos/products/lookup", response_model=POSProductLookupOut)
def pos_product_lookup(
    code: str,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Fast product lookup by barcode or SKU for POS scanning (<50ms).
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    clean_code = code.strip()
    if not clean_code:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Code is required.")

    # Try barcode first, then SKU
    prod = get_product_by_barcode(session, tenant.id, clean_code)
    if not prod:
        prod = get_product_by_sku(session, tenant.id, clean_code)

    if not prod:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"No product found for code '{clean_code}'.")

    on_hand = get_total_stock_on_hand(session, tenant.id, prod.id)

    return POSProductLookupOut(
        id=str(prod.id),
        sku=prod.sku,
        barcode=prod.barcode,
        name=prod.name,
        baseUom=prod.base_uom,
        sellingPriceEtb=santim_to_etb(prod.selling_price_santim),
        costPriceEtb=santim_to_etb(prod.cost_price_santim),
        onHand=on_hand,
    )


@router.get("/pos/catalog-sync", response_model=POSCatalogSyncOut)
def pos_catalog_sync(
    updated_since: str | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Lightweight delta/full catalog sync endpoint for offline-first PWA caching:
    - Products: active items with barcodes, SKUs, santim prices, and total on-hand stock.
    - Customers: active shops with outstanding credit balances in integer santim.
    - Cursor timestamp: serverTime in ISO 8601 UTC.
    Strictly enforces PostgreSQL RLS (set_tenant).
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    since_dt: datetime | None = None
    if updated_since:
        clean_since = updated_since.strip().replace(" ", "+").replace("Z", "+00:00")
        try:
            since_dt = datetime.fromisoformat(clean_since)
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid updated_since format. Expected ISO 8601.")

    now_utc = datetime.now(timezone.utc)

    # 1. Products Query
    prod_query = select(Product).where(Product.tenant_id == tenant.id, Product.is_active == True)
    if since_dt:
        prod_query = prod_query.where(Product.updated_at >= since_dt)
    prod_query = prod_query.order_by(Product.name.asc())
    products = session.execute(prod_query).scalars().all()

    # Pre-aggregate stock on hand across all warehouses for this tenant in one query
    stock_query = (
        select(StockLevel.product_id, func.coalesce(func.sum(StockLevel.quantity_on_hand), 0))
        .where(StockLevel.tenant_id == tenant.id)
        .group_by(StockLevel.product_id)
    )
    stock_map = dict(session.execute(stock_query).all())

    product_items = [
        POSCatalogProductItem(
            id=str(p.id),
            sku=p.sku,
            barcode=p.barcode,
            name=p.name,
            retailPriceSantim=p.selling_price_santim,
            retailPriceEtb=santim_to_etb(p.selling_price_santim),
            costPriceSantim=p.cost_price_santim,
            quantityOnHand=stock_map.get(p.id, 0),
            minStockLevel=p.min_stock_level,
            updatedAt=p.updated_at.isoformat(),
        )
        for p in products
    ]

    # 2. Customers / Retailers with Outstanding Credit Balances
    report = generate_aging_report(session, tenant_id=tenant.id, as_of_date=now_utc.date())
    summaries = {s.retailer_id: s for s in report.retailers}

    retailer_query = select(Retailer).where(Retailer.tenant_id == tenant.id).order_by(Retailer.name.asc())
    retailers = session.execute(retailer_query).scalars().all()

    customer_items = []
    for r in retailers:
        open_santim = summaries[r.id].total_outstanding_santim if r.id in summaries else 0
        customer_items.append(
            POSCatalogCustomerItem(
                id=str(r.id),
                name=r.name,
                phone=r.phone,
                openBalanceSantim=open_santim,
                openBalanceEtb=santim_to_etb(open_santim),
                updatedAt=r.created_at.isoformat(),
            )
        )

    return POSCatalogSyncOut(
        products=product_items,
        customers=customer_items,
        serverTime=now_utc.isoformat(),
    )



@router.get("/pos/shift-summary", response_model=POSShiftSummaryOut)
def pos_shift_summary(
    date_str: str | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    BI summary of daily POS shift: tender mix (Cash vs Mobile Money vs Credit),
    top-selling SKUs, and stock velocity reorder alerts.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    shift_d = None
    if date_str:
        try:
            shift_d = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date format. Expected YYYY-MM-DD.")

    report = compute_pos_shift_intelligence(session, tenant_id=tenant.id, shift_date=shift_d)

    return POSShiftSummaryOut(
        shiftDate=report.shift_date.isoformat(),
        totalSalesEtb=report.total_sales_etb,
        totalTransactions=report.total_transactions,
        tenderBreakdown=[
            POSTenderShareOut(
                paymentMethod=t.payment_method,
                totalEtb=t.total_etb,
                percentageShare=t.percentage_share,
            )
            for t in report.tender_breakdown
        ],
        topSellingSkus=[
            POSTopSKUOut(
                productId=str(s.product_id),
                sku=s.sku,
                name=s.name,
                unitsSold=s.units_sold,
                revenueEtb=s.revenue_etb,
            )
            for s in report.top_selling_skus
        ],
        stockAlerts=[
            POSStockAlertOut(
                productId=str(a.product_id),
                sku=a.sku,
                name=a.name,
                onHand=a.on_hand,
                minStockLevel=a.min_stock_level,
                urgency=a.urgency,
                recommendation=a.recommendation,
            )
            for a in report.stock_alerts
        ],
    )


# ---------------------------------------------------------------------------
# I. End-of-Day "Daily Close" Reconciliation & AI Variance Briefing
# ---------------------------------------------------------------------------
@router.get("/daily-close/preview", response_model=DailyClosePreviewOut)
def get_daily_close_preview_endpoint(
    shift_date: str | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Read-only preview of expected cash drawer balance, digital transfers (Telebirr/CBE),
    and net credit activity for a given shift date.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    target_date = datetime.now(timezone.utc).date()
    if shift_date:
        try:
            target_date = datetime.strptime(shift_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date format. Expected YYYY-MM-DD.")

    preview = get_daily_close_preview(session, tenant_id=tenant.id, shift_date=target_date)
    now_utc = datetime.now(timezone.utc)

    return DailyClosePreviewOut(
        shiftDate=preview.shift_date.isoformat(),
        expectedCashEtb=santim_to_etb(preview.expected_cash_santim),
        expectedTelebirrEtb=santim_to_etb(preview.expected_telebirr_santim),
        expectedCbeEtb=santim_to_etb(preview.expected_cbe_santim),
        expectedBoaEtb=santim_to_etb(preview.expected_boa_santim),
        digitalL2VerifiedCount=preview.digital_l2_verified_count,
        digitalUnverifiedCount=preview.digital_unverified_count,
        creditIssuedEtb=santim_to_etb(preview.credit_issued_santim),
        creditRepaidEtb=santim_to_etb(preview.credit_repaid_santim),
        netReceivablesDeltaEtb=santim_to_etb(preview.net_receivables_delta_santim),
        grossSalesEtb=santim_to_etb(preview.gross_sales_santim),
        isAlreadyClosed=preview.is_already_closed,
        closedAt=format_timestamp(preview.closed_at, now_utc) if preview.closed_at else None,
        existingVarianceEtb=santim_to_etb(preview.existing_variance_santim) if preview.existing_variance_santim is not None else None,
        cashInflowsEtb=santim_to_etb(preview.cash_inflows_santim),
        totalExpensesEtb=santim_to_etb(preview.total_expenses_santim),
        voidedCashRefundsEtb=santim_to_etb(preview.voided_cash_refunds_santim),
        expenseBreakdown={
            k: santim_to_etb(v)
            for k, v in (preview.expense_breakdown_santim or {}).items()
        },
    )


@router.post("/daily-close/submit", response_model=DailyCloseResultOut)
def submit_daily_close_endpoint(
    body: DailyCloseSubmitIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Submit and finalize End-of-Day Daily Close reconciliation.
    Locks the shift date against duplicate closes, computes exact integer santim variance,
    enforces RBAC approval on large variances (> 50.00 ETB), and appends daily_close.completed event.
    """
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    try:
        target_date = datetime.strptime(body.shiftDate.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid shiftDate format. Expected YYYY-MM-DD.")

    try:
        counted_santim = etb_to_santim(body.countedCashEtb)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    user_role_str = str(user.role.value if hasattr(user.role, "value") else user.role)

    try:
        result = submit_daily_close(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            user_role=user_role_str,
            idempotency_key=body.idempotencyKey,
            shift_date=target_date,
            counted_cash_santim=counted_santim,
            variance_reason_note=body.varianceReasonNote,
            allow_reopen=body.allowReopen,
        )
    except DailyCloseAlreadyCompletedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    except DailyCloseVarianceApprovalRequiredError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))
    except (DailyCloseValidationError, ValueError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))

    session.commit()
    now_utc = datetime.now(timezone.utc)

    return DailyCloseResultOut(
        ok=True,
        closeoutId=str(result.closeout_id),
        shiftDate=result.shift_date.isoformat(),
        expectedCashEtb=santim_to_etb(result.expected_cash_santim),
        countedCashEtb=santim_to_etb(result.counted_cash_santim),
        cashVarianceEtb=santim_to_etb(result.cash_variance_santim),
        expectedTelebirrEtb=santim_to_etb(result.expected_telebirr_santim),
        expectedCbeEtb=santim_to_etb(result.expected_cbe_santim),
        expectedBoaEtb=santim_to_etb(result.expected_boa_santim),
        creditIssuedEtb=santim_to_etb(result.credit_issued_santim),
        creditRepaidEtb=santim_to_etb(result.credit_repaid_santim),
        netReceivablesDeltaEtb=santim_to_etb(result.net_receivables_delta_santim),
        varianceReasonNote=result.variance_reason_note,
        closedAt=format_timestamp(result.closed_at, now_utc),
        totalExpensesEtb=santim_to_etb(result.total_expenses_santim),
        voidedCashRefundsEtb=santim_to_etb(result.voided_cash_refunds_santim),
    )


def _map_margin_alert(a: dict) -> MarginCompressionAlertOut:
    return MarginCompressionAlertOut(
        productId=a["product_id"],
        sku=a["sku"],
        name=a["name"],
        sellingPriceEtb=santim_to_etb(a["selling_price_santim"]),
        sellingPriceSantim=a["selling_price_santim"],
        costPriceEtb=santim_to_etb(a["cost_price_santim"]),
        costPriceSantim=a["cost_price_santim"],
        previousCostSantim=a.get("previous_cost_santim", 0),
        newCostSantim=a.get("new_cost_santim", a["cost_price_santim"]),
        marginPct=a["margin_pct"],
        severity=a["severity"],
        recommendedSellingPriceEtb=santim_to_etb(a["recommended_selling_price_santim"]),
        recommendedSellingPriceSantim=a["recommended_selling_price_santim"],
        recommendedAction=a["recommended_action"],
    )


def _map_batch_alert(b: dict) -> BatchHealthAlertOut:
    return BatchHealthAlertOut(
        alertType=b["alert_type"],
        productId=b["product_id"],
        sku=b["sku"],
        name=b["name"],
        batchNumber=b.get("batch_number"),
        expiryDate=b.get("expiry_date"),
        daysRemaining=b.get("days_remaining"),
        quantity=b["quantity"],
        atRiskValueEtb=santim_to_etb(b["at_risk_value_santim"]),
        atRiskValueSantim=b["at_risk_value_santim"],
        urgency=b["urgency"],
        recommendedAction=b["recommended_action"],
    )


@router.get("/daily-close/briefing", response_model=DailyBriefingOut)
def get_daily_close_briefing_endpoint(
    shift_date: str | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Read-only Daily Business Briefing & Action Plan (የዕለት የንግድ ማጠቃለያ) for Daily Close:
    - Part 1: What Happened Today (financial totals, real COGS & gross margin, variance vs 7-day avg)
    - Part 2: Why It Happened (top revenue SKUs, variance root causes, credit dynamics, margin notes)
    - Part 3: What To Do Tomorrow (prioritized actions, margin compression & batch/overstock alerts)
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    target_date = datetime.now(timezone.utc).date()
    if shift_date:
        try:
            target_date = datetime.strptime(shift_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date format. Expected YYYY-MM-DD.")

    briefing = compute_daily_close_briefing(session, tenant_id=tenant.id, shift_date=target_date)

    return DailyBriefingOut(
        shiftDate=briefing.shift_date.isoformat(),
        ethiopianDate=briefing.ethiopian_date_am,
        ethiopianDateBilingual=briefing.ethiopian_date_bilingual,
        whatHappened=DailyBriefingWhatHappenedOut(
            shiftDate=briefing.what_happened.shift_date.isoformat(),
            grossSalesEtb=briefing.what_happened.gross_sales_etb,
            netCashCollectedEtb=briefing.what_happened.net_cash_collected_etb,
            digitalTransfersTotalEtb=briefing.what_happened.digital_transfers_total_etb,
            creditDeltaEtb=briefing.what_happened.credit_delta_etb,
            cashVarianceEtb=briefing.what_happened.cash_variance_etb,
            varianceStatus=briefing.what_happened.variance_status,
            salesGrowthVs7dayAvgPct=briefing.what_happened.sales_growth_vs_7day_avg_pct,
            totalCogsEtb=briefing.what_happened.total_cogs_etb,
            grossProfitEtb=briefing.what_happened.gross_profit_etb,
            grossMarginPct=briefing.what_happened.gross_margin_pct,
            totalCogsSantim=briefing.what_happened.total_cogs_santim,
            grossProfitSantim=briefing.what_happened.gross_profit_santim,
            cashExpensesEtb=briefing.what_happened.cash_expenses_etb,
            netCashFlowEtb=briefing.what_happened.net_cash_flow_etb,
            voidedSalesCount=briefing.what_happened.voided_sales_count,
        ),
        whyItHappened=DailyBriefingWhyItHappenedOut(
            topRevenueSkus=[
                DailyBriefingTopSKUOut(
                    sku=s.sku,
                    name=s.name,
                    unitsSold=s.units_sold,
                    revenueEtb=s.revenue_etb,
                )
                for s in briefing.why_it_happened.top_revenue_skus
            ],
            cashVarianceNarrative=briefing.why_it_happened.cash_variance_narrative,
            creditExpansionNarrative=briefing.why_it_happened.credit_expansion_narrative,
            tenderMixNarrative=briefing.why_it_happened.tender_mix_narrative,
            grossMarginNarrative=briefing.why_it_happened.gross_margin_narrative,
            expenseInsightNarrative=briefing.why_it_happened.expense_insight_narrative,
        ),
        whatToDoTomorrow=DailyBriefingWhatToDoTomorrowOut(
            prioritizedActions=[
                DailyBriefingActionItemOut(
                    priority=a.priority,
                    category=a.category,
                    title=a.title,
                    description=a.description,
                    urgency=a.urgency,
                )
                for a in briefing.what_to_do_tomorrow.prioritized_actions
            ],
            marginCompressionAlerts=[
                _map_margin_alert(a)
                for a in (briefing.what_to_do_tomorrow.margin_compression_alerts or [])
            ],
            batchHealthAlerts=[
                _map_batch_alert(b)
                for b in (briefing.what_to_do_tomorrow.batch_health_alerts or [])
            ],
        ),
    )


@router.post("/payments/verify-digital", response_model=DigitalVerifyOut)
def verify_digital_payment_endpoint(
    body: DigitalVerifyIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Verifies a digital payment (Telebirr or CBE Birr) using SMS slip or reference code.
    - Prevents duplicate reference reuse (409 Conflict).
    - Promotes unverified L4 lines to L2 verified evidence.
    - Emits payment.verified or payment.duplicate_flagged audit events.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    line_id = _parse_uuid(body.paymentLineId, "paymentLineId") if body.paymentLineId else None
    expected_santim = etb_to_santim(body.expectedAmountEtb) if body.expectedAmountEtb is not None else None

    try:
        result = verify_and_record_digital_receipt(
            session,
            tenant_id=tenant.id,
            user_id=principal.user.id,
            receipt_text_or_reference=body.receiptTextOrReference,
            payment_line_id=line_id,
            expected_amount_santim=expected_santim,
        )
        session.commit()
    except DuplicatePaymentReferenceError as exc:
        session.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    except InvalidReceiptError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except PaymentLineNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))

    return DigitalVerifyOut(
        verificationId=str(result.verification_id),
        tenantId=str(result.tenant_id),
        paymentLineId=str(result.payment_line_id),
        provider=result.provider,
        reference=result.reference,
        amountEtb=result.amount_etb,
        evidenceLevel=result.evidence_level,
        isAutoMatched=result.is_auto_matched,
        payerName=result.payer_name,
        payerPhone=result.payer_phone,
        verifiedAt=result.verified_at.isoformat(),
        verificationSource=result.verification_source,
        warning=result.warning,
    )


@router.get("/payments/unverified-queue", response_model=list[UnverifiedPaymentQueueItemOut])
def get_unverified_payments_queue_endpoint(
    as_of_date: str | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Returns unverified digital payment lines (L4) awaiting cashier/manager verification.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    target_date = None
    if as_of_date:
        try:
            target_date = datetime.strptime(as_of_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date format. Expected YYYY-MM-DD.")

    audit = compute_digital_leakage_audit(session, tenant_id=tenant.id, as_of_date=target_date)

    return [
        UnverifiedPaymentQueueItemOut(
            paymentLineId=str(item.payment_line_id),
            amountEtb=item.amount_etb,
            amountSantim=item.amount_santim,
            valueDate=item.value_date.isoformat(),
            sourceRef=item.source_ref,
            rawReference=item.raw_reference,
            counterpartyName=item.counterparty_name,
            counterpartyAccount=item.counterparty_account,
            providerGuess=item.provider_guess,
            createdAt=item.created_at.isoformat(),
        )
        for item in audit.unverified_lines
    ]


@router.get("/payments/digital-leakage-audit", response_model=DigitalLeakageAuditOut)
def get_digital_leakage_audit_endpoint(
    as_of_date: str | None = None,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    BI report summarizing digital leakage, verified vs unverified volume, and leakage risk rate.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    target_date = None
    if as_of_date:
        try:
            target_date = datetime.strptime(as_of_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date format. Expected YYYY-MM-DD.")

    audit = compute_digital_leakage_audit(session, tenant_id=tenant.id, as_of_date=target_date)

    return DigitalLeakageAuditOut(
        asOfDate=audit.as_of_date.isoformat() if audit.as_of_date else None,
        totalDigitalVolumeEtb=audit.total_digital_volume_etb,
        verifiedDigitalVolumeEtb=audit.verified_digital_volume_etb,
        unverifiedDigitalVolumeEtb=audit.unverified_digital_volume_etb,
        leakageRiskRatePercent=audit.leakage_risk_rate_percent,
        verifiedCount=audit.verified_count,
        unverifiedCount=audit.unverified_count,
        unverifiedLines=[
            UnverifiedPaymentQueueItemOut(
                paymentLineId=str(item.payment_line_id),
                amountEtb=item.amount_etb,
                amountSantim=item.amount_santim,
                valueDate=item.value_date.isoformat(),
                sourceRef=item.source_ref,
                rawReference=item.raw_reference,
                counterpartyName=item.counterparty_name,
                counterpartyAccount=item.counterparty_account,
                providerGuess=item.provider_guess,
                createdAt=item.created_at.isoformat(),
            )
            for item in audit.unverified_lines
        ],
    )


# ---------------------------------------------------------------------------
# J. Stock Receiving, Supplier Management & Margin Health BI (Module 006)
# ---------------------------------------------------------------------------
@router.get("/inventory/suppliers", response_model=SuppliersListOut)
def get_inventory_suppliers_endpoint(
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Returns active tenant suppliers and tracked credit payables."""
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    suppliers = list_suppliers(session, tenant.id)
    payables = get_supplier_payables_map(session, tenant.id)

    return SuppliersListOut(
        suppliers=[
            SupplierOut(
                id=str(s.id),
                name=s.name,
                phone=s.phone,
                tin_number=s.tin_number,
                lead_time_days=s.lead_time_days,
                payment_terms_days=s.payment_terms_days,
                outstanding_payable_santim=payables.get(str(s.id), 0),
                outstanding_payable_etb=santim_to_etb(payables.get(str(s.id), 0)),
            )
            for s in suppliers
        ]
    )


@router.post("/inventory/suppliers", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def create_inventory_supplier_endpoint(
    body: SupplierCreateRequestIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """Creates a supplier for stock receiving. Forbidden for Cashiers (403)."""
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    try:
        assert_stock_modify_role(user.role)
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))

    clean_name = body.name.strip()
    existing = session.execute(
        select(Supplier).where(
            Supplier.tenant_id == tenant.id,
            Supplier.name == clean_name,
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Supplier '{clean_name}' already exists.")

    try:
        with session.begin_nested():
            sup = create_supplier(
                session,
                tenant_id=tenant.id,
                name=clean_name,
                phone=body.phone,
                tin_number=body.tin_number,
                lead_time_days=body.lead_time_days,
                payment_terms_days=body.payment_terms_days,
            )
        session.commit()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Supplier '{clean_name}' already exists.")
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    return SupplierOut(
        id=str(sup.id),
        name=sup.name,
        phone=sup.phone,
        tin_number=sup.tin_number,
        lead_time_days=sup.lead_time_days,
        payment_terms_days=sup.payment_terms_days,
        outstanding_payable_santim=0,
        outstanding_payable_etb=0.0,
    )


@router.post("/inventory/receive-batch", response_model=ReceiveBatchOut)
def receive_stock_batch_endpoint(
    body: ReceiveBatchIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Atomic multi-line supplier stock delivery receiving:
    - RBAC: Storekeepers, Managers, Warehouse Managers, Owners allowed; Cashiers 403 Forbidden.
    - Enforces integer santim unit costs (Decimal conversion when ETB is passed).
    - Idempotent via client UUID idempotencyKey.
    - Increments stock levels, logs StockMovement(receipt), updates WAC/unit cost,
      tracks batch/expiry, creates/updates PurchaseOrder when supplier given, and appends
      inventory.stock_received event.
    """
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    wh_id = _parse_uuid(body.warehouseId, "warehouseId") if body.warehouseId else None
    sup_id = _parse_uuid(body.supplierId, "supplierId") if body.supplierId else None
    po_id = _parse_uuid(body.purchaseOrderId, "purchaseOrderId") if body.purchaseOrderId else None

    line_inputs: list[ReceiveBatchItemInput] = []
    for it in body.items:
        prod_id = _parse_uuid(it.productId, "productId")
        if it.unitCostSantim is not None:
            unit_cost_santim = int(it.unitCostSantim)
        elif it.unitCostEtb is not None:
            try:
                unit_cost_santim = etb_to_santim_non_negative(it.unitCostEtb)
            except ValueError as exc:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
        else:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Each item must supply unitCostSantim or unitCostEtb.",
            )

        exp_date = None
        if it.expiryDate and it.expiryDate.strip():
            try:
                exp_date = datetime.strptime(it.expiryDate.strip(), "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Invalid expiryDate '{it.expiryDate}'. Expected YYYY-MM-DD.",
                )

        line_inputs.append(
            ReceiveBatchItemInput(
                product_id=prod_id,
                quantity=it.quantity,
                unit_cost_santim=unit_cost_santim,
                batch_number=it.batchNumber,
                expiry_date=exp_date,
            )
        )

    user_role_str = str(user.role.value if hasattr(user.role, "value") else user.role)

    try:
        result = receive_stock_batch(
            session,
            tenant_id=tenant.id,
            actor_id=user.id,
            user_role=user_role_str,
            idempotency_key=body.idempotencyKey,
            items=line_inputs,
            warehouse_id=wh_id,
            supplier_id=sup_id,
            purchase_order_id=po_id,
            payment_status=body.paymentStatus,
            payment_reference=body.paymentReference,
            supplier_invoice_number=body.supplierInvoiceNumber,
            costing_method=body.costingMethod,
            notes=body.notes,
        )
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))
    except (ProductNotFoundError, WarehouseNotFoundError, SupplierNotFoundError, PurchaseOrderNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    session.commit()

    return ReceiveBatchOut(
        ok=True,
        receiptId=str(result.receipt_id),
        purchaseOrderId=str(result.purchase_order_id) if result.purchase_order_id else None,
        warehouseId=str(result.warehouse_id),
        supplierId=str(result.supplier_id) if result.supplier_id else None,
        paymentStatus=result.payment_status,
        evidenceLevel=result.evidence_level,
        paymentReference=result.payment_reference,
        totalCostSantim=result.total_cost_santim,
        totalCostEtb=santim_to_etb(result.total_cost_santim),
        supplierPayableSantim=result.supplier_payable_santim,
        supplierPayableEtb=santim_to_etb(result.supplier_payable_santim),
        itemsCount=result.items_count,
        items=[
            ReceiveBatchLineOut(
                productId=str(r.product_id),
                sku=r.sku,
                name=r.name,
                quantity=r.quantity,
                unitCostSantim=r.unit_cost_santim,
                unitCostEtb=santim_to_etb(r.unit_cost_santim),
                previousCostSantim=r.previous_cost_santim,
                newCostSantim=r.new_cost_santim,
                newOnHand=r.new_on_hand,
                batchNumber=r.batch_number,
                expiryDate=r.expiry_date,
                movementId=str(r.movement_id),
                marginPctAfter=r.margin_pct_after,
                marginCompressed=r.margin_compressed,
            )
            for r in result.items
        ],
        marginAlertsTriggered=[
            MarginCompressionAlertOut(
                productId=str(a.product_id),
                sku=a.sku,
                name=a.name,
                sellingPriceEtb=santim_to_etb(a.selling_price_santim),
                sellingPriceSantim=a.selling_price_santim,
                costPriceEtb=santim_to_etb(a.new_cost_santim),
                costPriceSantim=a.new_cost_santim,
                previousCostSantim=a.previous_cost_santim,
                newCostSantim=a.new_cost_santim,
                marginPct=a.margin_pct,
                severity=a.severity,
                recommendedSellingPriceEtb=santim_to_etb(a.recommended_selling_price_santim),
                recommendedSellingPriceSantim=a.recommended_selling_price_santim,
                recommendedAction=a.recommended_action,
            )
            for a in result.margin_alerts_triggered
        ],
        isIdempotentReplay=result.is_idempotent_replay,
        receivedAt=result.received_at.isoformat(),
    )


@router.get("/inventory/margin-health", response_model=MarginHealthOut)
def get_inventory_margin_health_endpoint(
    days: int = Query(30, ge=1, le=365),
    expiry_days: int = Query(30, ge=1, le=365),
    margin_threshold_pct: float = Query(10.0, ge=0.0, le=90.0),
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Strictly read-only Business Intelligence report:
    - Real period COGS, gross profit (revenue - COGS), and gross margin %.
    - Margin Compression Alerts (< 10% retail margin) with repricing guidance.
    - Near-Expiry & Overstocked batch alerts with promotional/bundle actions.
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    report = compute_inventory_margin_health(
        session,
        tenant.id,
        days=days,
        expiry_days=expiry_days,
        margin_threshold_pct=margin_threshold_pct,
    )

    return MarginHealthOut(
        periodDays=report["period_days"],
        periodRevenueSantim=report["period_revenue_santim"],
        periodRevenueEtb=santim_to_etb(report["period_revenue_santim"]),
        periodCogsSantim=report["period_cogs_santim"],
        periodCogsEtb=santim_to_etb(report["period_cogs_santim"]),
        periodGrossProfitSantim=report["period_gross_profit_santim"],
        periodGrossProfitEtb=santim_to_etb(report["period_gross_profit_santim"]),
        periodGrossMarginPercentage=report["period_gross_margin_percentage"],
        totalStockValueCostSantim=report["total_stock_value_cost_santim"],
        totalStockValueRetailSantim=report["total_stock_value_retail_santim"],
        marginCompressionAlerts=[_map_margin_alert(a) for a in report["margin_compression_alerts"]],
        nearExpiryAlerts=[_map_batch_alert(b) for b in report["near_expiry_alerts"]],
        overstockAlerts=[_map_batch_alert(b) for b in report["overstock_alerts"]],
        recentCostChanges=[
            RecentCostChangeOut(
                productId=c["product_id"],
                sku=c["sku"],
                name=c["name"],
                previousCostSantim=c["previous_cost_santim"],
                newCostSantim=c["new_cost_santim"],
                deltaSantim=c["delta_santim"],
                receivedAt=c["received_at"],
            )
            for c in report["recent_cost_changes"]
        ],
    )


# ---------------------------------------------------------------------------
# K. Bilingual Receipt Sharing & Print Audit (Module 007)
# ---------------------------------------------------------------------------
@router.get("/receipts/pos/{invoice_id}", response_model=POSReceiptOut)
def get_pos_receipt_endpoint(
    invoice_id: str,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Return canonical bilingual (Amharic + English) receipt & 32-column ESC/POS lines
    for a completed POS checkout invoice. Enforces strict Tenant RLS (set_tenant).
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    inv_uuid = _parse_uuid(invoice_id, "invoiceId")
    try:
        receipt = build_pos_receipt(session, tenant_id=tenant.id, invoice_id=inv_uuid)
    except ReceiptNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))

    return POSReceiptOut(
        invoiceId=str(receipt.invoice_id),
        receiptNumber=receipt.receipt_number,
        dateTimeIso=receipt.date_time_iso,
        dateTimeEatFormatted=receipt.date_time_eat_formatted,
        shopName=receipt.shop_name,
        shopPhone=receipt.shop_phone,
        shopTin=receipt.shop_tin,
        customerId=str(receipt.customer_id),
        customerName=receipt.customer_name,
        customerPhone=receipt.customer_phone,
        items=[
            POSReceiptLineItemOut(
                productId=str(it.product_id),
                sku=it.sku,
                name=it.name,
                quantity=it.quantity,
                uom=it.uom,
                unitPriceSantim=it.unit_price_santim,
                unitPriceEtb=santim_to_etb(it.unit_price_santim),
                subtotalSantim=it.subtotal_santim,
                subtotalEtb=santim_to_etb(it.subtotal_santim),
            )
            for it in receipt.items
        ],
        subtotalSantim=receipt.subtotal_santim,
        subtotalEtb=santim_to_etb(receipt.subtotal_santim),
        discountSantim=receipt.discount_santim,
        discountEtb=santim_to_etb(receipt.discount_santim),
        totalSantim=receipt.total_santim,
        totalEtb=santim_to_etb(receipt.total_santim),
        tenders=[
            POSReceiptTenderOut(
                method=td.method,
                labelEn=td.label_en,
                labelAm=td.label_am,
                amountSantim=td.amount_santim,
                amountEtb=santim_to_etb(td.amount_santim),
                reference=td.reference,
                evidenceLevel=td.evidence_level,
                statusLabelEn=td.status_label_en,
                statusLabelAm=td.status_label_am,
            )
            for td in receipt.tenders
        ],
        creditAddedSantim=receipt.credit_added_santim,
        creditAddedEtb=santim_to_etb(receipt.credit_added_santim),
        invoiceRemainingSantim=receipt.invoice_remaining_santim,
        invoiceRemainingEtb=santim_to_etb(receipt.invoice_remaining_santim),
        customerOpenBalanceSantim=receipt.customer_open_balance_santim,
        customerOpenBalanceEtb=santim_to_etb(receipt.customer_open_balance_santim),
        textBilingual=receipt.text_bilingual,
        textAm=receipt.text_am,
        textEn=receipt.text_en,
        escposLines=receipt.escpos_lines,
    )


@router.get("/receipts/repayment/{payment_line_id}", response_model=RepaymentReceiptOut)
def get_repayment_receipt_endpoint(
    payment_line_id: str,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Return canonical bilingual credit repayment receipt by payment line UUID, event UUID,
    or repayment reference / idempotency key. Enforces strict Tenant RLS (set_tenant).
    """
    tenant = principal.tenant
    set_tenant(session, tenant.id)

    try:
        receipt = build_repayment_receipt(
            session,
            tenant_id=tenant.id,
            payment_line_or_ref=payment_line_id,
        )
    except ReceiptNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))

    return RepaymentReceiptOut(
        repaymentId=str(receipt.repayment_id),
        receiptNumber=receipt.receipt_number,
        dateTimeIso=receipt.date_time_iso,
        dateTimeEatFormatted=receipt.date_time_eat_formatted,
        shopName=receipt.shop_name,
        shopPhone=receipt.shop_phone,
        shopTin=receipt.shop_tin,
        customerId=str(receipt.customer_id),
        customerName=receipt.customer_name,
        customerPhone=receipt.customer_phone,
        previousBalanceSantim=receipt.previous_balance_santim,
        previousBalanceEtb=santim_to_etb(receipt.previous_balance_santim),
        amountPaidSantim=receipt.amount_paid_santim,
        amountPaidEtb=santim_to_etb(receipt.amount_paid_santim),
        remainingBalanceSantim=receipt.remaining_balance_santim,
        remainingBalanceEtb=santim_to_etb(receipt.remaining_balance_santim),
        paymentMethod=receipt.payment_method,
        reference=receipt.reference,
        evidenceLevel=receipt.evidence_level,
        notes=receipt.notes,
        allocations=[
            RepaymentReceiptAllocationOut(
                invoiceId=str(a.invoice_id),
                invoiceNumber=a.invoice_number,
                allocatedSantim=a.allocated_santim,
                allocatedEtb=santim_to_etb(a.allocated_santim),
                remainingSantim=a.remaining_santim,
                remainingEtb=santim_to_etb(a.remaining_santim),
                state=a.state,
            )
            for a in receipt.allocations
        ],
        textBilingual=receipt.text_bilingual,
        textAm=receipt.text_am,
        textEn=receipt.text_en,
        escposLines=receipt.escpos_lines,
    )


@router.post("/receipts/log-share", response_model=ReceiptLogShareOut)
def log_receipt_share_endpoint(
    body: ReceiptLogShareIn,
    session: Session = Depends(get_session),
    principal: ApiPrincipal = Depends(api_auth),
):
    """
    Append an idempotent `receipt.shared` event into the append-only `events` table
    when a merchant shares or thermal-prints a receipt.
    """
    tenant, user = principal.tenant, principal.user
    set_tenant(session, tenant.id)

    resource_uuid = _parse_uuid(body.resourceId, "resourceId")
    try:
        res = log_receipt_share(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            idempotency_key=body.idempotencyKey,
            receipt_type=body.receiptType,
            resource_id=resource_uuid,
            channel=body.channel,
            language=body.language,
            has_recipient_phone=bool(body.recipientPhone and body.recipientPhone.strip()),
        )
    except ReceiptNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))
    except InvalidReceiptShareError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    session.commit()

    return ReceiptLogShareOut(
        ok=True,
        eventId=str(res.event_id),
        receiptType=res.receipt_type,
        resourceId=str(res.resource_id),
        channel=res.channel,
        language=res.language,
        isIdempotentReplay=res.is_idempotent_replay,
        loggedAt=res.logged_at.isoformat(),
    )




