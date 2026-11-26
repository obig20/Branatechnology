"""
app/api/v1/auth.py

JSON auth endpoints for the Daily Close PWA:
  POST /api/v1/auth/login   – exchange credentials for a Bearer token
  POST /api/v1/auth/logout  – terminate the current session
  GET  /api/v1/auth/me      – return the authenticated principal

Rules:
  Rule 3 – set_tenant() is called immediately after session validation
            (done inside deps._authenticate, which api_auth calls).
            Login is the exception: tenant is unknown until we find the user,
            so we call set_tenant() ourselves after the lookup.
  Rule 4 – every state change appends an event.
"""

from __future__ import annotations

from datetime import datetime, timezone
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.api.v1.deps import ApiPrincipal, _bearer_token, api_auth
from app.api.v1.schemas import AuthOut, LoginIn, OkOut, ShopRegisterIn, UserOut
from app.channels.web.routes import _get_client_ip
from app.inventory.service import create_warehouse
from app.kernel.auth import (
    AuthError,
    create_user_session,
    hash_password,
    normalize_identifier,
    terminate_session,
    validate_signup_password_strength,
    verify_password,
)
from app.kernel.db import get_session
from app.kernel.events import append_event
from app.kernel.models import Tenant, User
from app.kernel.persistent_rate_limit import (
    check_persistent_rate_limit,
    check_user_soft_throttle,
    is_account_locked_for_request,
    record_failed_login,
    record_successful_login,
)
from app.kernel.tenant import set_tenant

router = APIRouter(prefix="/auth", tags=["auth"])

_LOGIN_MAX_REQUESTS = 10
_LOGIN_WINDOW_SECONDS = 60
_REGISTER_MAX_REQUESTS = 5
_REGISTER_WINDOW_SECONDS = 3600


def _user_out(user: User, tenant_name: str) -> UserOut:
    return UserOut(
        id=str(user.id),
        displayName=str(user.display_name or user.email or user.phone or ""),
        role=str(user.role),
        tenantId=str(user.tenant_id),
        tenantName=tenant_name,
    )


@router.post("/login", response_model=AuthOut)
async def login(
    body: LoginIn,
    request: Request,
    session: Session = Depends(get_session),
) -> AuthOut:
    client_ip: str = _get_client_ip(request) or "unknown"
    user_agent: str | None = request.headers.get("User-Agent")

    # Rate-limit by IP to slow brute-force attempts.
    try:
        check_persistent_rate_limit(
            session,
            key=f"login:ip:{client_ip}",
            max_requests=_LOGIN_MAX_REQUESTS,
            window_seconds=_LOGIN_WINDOW_SECONDS,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please wait a minute and try again.",
        )

    normalized = normalize_identifier(body.identifier)

    # Look up user globally (tenant is unknown before auth) via SECURITY DEFINER function under PostgreSQL (SEC-09)
    user_row = None
    if session.bind and session.bind.dialect.name == "postgresql":
        user_row = session.execute(
            text("SELECT id, tenant_id, role, display_name, email, phone, password_hash, is_active, failed_login_attempts, locked_until FROM lookup_user_by_identifier(:ident)"),
            {"ident": normalized},
        ).mappings().first()
    else:
        u = session.execute(
            select(User).where(
                User.is_active.is_(True),
                or_(
                    func.lower(User.email) == normalized,
                    User.phone == normalized,
                    func.lower(User.display_name) == normalized,
                ),
            )
        ).scalar_one_or_none()
        if u:
            user_row = {
                "id": u.id,
                "tenant_id": u.tenant_id,
                "role": u.role,
                "display_name": u.display_name,
                "email": u.email,
                "phone": u.phone,
                "password_hash": u.password_hash,
                "is_active": u.is_active,
                "failed_login_attempts": u.failed_login_attempts,
                "locked_until": u.locked_until,
            }

    # Check account lock (reconciles SEC-05 per-IP delays with global admin lockout).
    if user_row and is_account_locked_for_request(
        session,
        user_id=user_row["id"],
        client_ip=client_ip,
        user_locked_until=user_row["locked_until"],
        failed_login_attempts=user_row["failed_login_attempts"],
    ):
        user_obj = None
        set_tenant(session, user_row["tenant_id"])
        user_obj = session.get(User, user_row["id"])
        record_failed_login(
            session,
            user=user_obj,
            ip_address=client_ip,
            tenant_id=user_row["tenant_id"],
            identifier=body.identifier,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is temporarily locked. Try again later.",
        )

    # Soft per-user throttle (tarpit delay) for distributed failed logins across multiple IPs
    if user_row and user_row.get("failed_login_attempts", 0) >= 5:
        throttle_delay = check_user_soft_throttle(
            session,
            failed_login_attempts=user_row.get("failed_login_attempts", 0),
        )
        if throttle_delay > 0.0:
            time.sleep(throttle_delay)

    if user_row is None or not user_row["is_active"] or not verify_password(user_row["password_hash"], body.password):
        user_obj = None
        if user_row:
            set_tenant(session, user_row["tenant_id"])
            user_obj = session.get(User, user_row["id"])
        record_failed_login(
            session,
            user=user_obj,
            ip_address=client_ip,
            tenant_id=user_row["tenant_id"] if user_row else None,
            identifier=body.identifier,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Rule 3 – bind tenant context before any further queries.
    set_tenant(session, user_row["tenant_id"])
    user = session.get(User, user_row["id"])
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found in tenant context.",
        )

    record_successful_login(session, user=user, ip_address=client_ip)

    _session_rec, raw_token = create_user_session(
        session,
        user=user,
        ip_address=client_ip,
        user_agent=user_agent,
    )

    # Rule 4 – audit event.
    append_event(
        session,
        tenant_id=user.tenant_id,
        event_type="auth.api_login",
        aggregate_type="user",
        aggregate_id=user.id,
        actor_id=user.id,
        payload={"ip": client_ip},
    )

    tenant_name = str(getattr(user, "tenant", None) and user.tenant.name or "")
    # Eager-load tenant name if the relationship is available.
    try:
        from app.kernel.models import Tenant
        tenant_obj = session.get(Tenant, user.tenant_id)
        tenant_name = str(tenant_obj.name) if tenant_obj else ""
    except Exception:
        tenant_name = ""

    return AuthOut(
        ok=True,
        token=raw_token,
        user=_user_out(user, tenant_name),
    )


@router.post("/logout", response_model=OkOut)
async def logout(
    request: Request,
    principal: ApiPrincipal = Depends(api_auth),
    session: Session = Depends(get_session),
) -> OkOut:
    # Extract the raw token that was used to authenticate this request.
    raw_token = _bearer_token(request) or request.cookies.get("dc_session", "")

    if raw_token:
        terminate_session(session, raw_token=raw_token)

    # Rule 4 – audit event.
    append_event(
        session,
        tenant_id=principal.tenant.id,
        event_type="auth.api_logout",
        aggregate_type="user",
        aggregate_id=principal.user.id,
        actor_id=principal.user.id,
        payload={},
    )

    return OkOut(ok=True)


@router.get("/me", response_model=AuthOut)
async def me(
    principal: ApiPrincipal = Depends(api_auth),
) -> AuthOut:
    tenant_name = str(getattr(principal.tenant, "name", ""))
    return AuthOut(
        ok=True,
        token="",  # We don't re-issue the token on /me
        user=_user_out(principal.user, tenant_name),
    )


@router.post("/register-shop", response_model=AuthOut, status_code=status.HTTP_201_CREATED)
async def register_shop(
    body: ShopRegisterIn,
    request: Request,
    session: Session = Depends(get_session),
) -> AuthOut:
    """
    Public self-serve shop onboarding: creates isolated Tenant, primary Warehouse,
    and Owner user, then issues a session token immediately.
    """
    client_ip: str = _get_client_ip(request) or "unknown"
    user_agent: str | None = request.headers.get("User-Agent")

    try:
        check_persistent_rate_limit(
            session,
            key=f"register:ip:{client_ip}",
            max_requests=_REGISTER_MAX_REQUESTS,
            window_seconds=_REGISTER_WINDOW_SECONDS,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Please try again later.",
            headers={"Retry-After": str(_REGISTER_WINDOW_SECONDS)},
        )

    if body.termsAccepted is False:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Consent to the Terms and Ethiopian Data Protection Notice (Proclamation No. 1321/2024) is required.",
        )

    shop_name = body.shopName.strip()
    owner_name = body.ownerName.strip()
    normalized = normalize_identifier(body.identifier)
    if not shop_name or not owner_name or not normalized:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Shop name, owner full name, and email/phone are required.",
        )

    # Check if identifier already exists globally
    if session.bind and session.bind.dialect.name == "postgresql":
        existing = session.execute(
            text("SELECT id FROM lookup_user_by_identifier(:ident)"),
            {"ident": normalized},
        ).first()
    else:
        existing = session.execute(
            select(User.id).where(
                or_(
                    func.lower(User.email) == normalized,
                    User.phone == normalized,
                )
            )
        ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email or phone already exists.",
        )

    try:
        validate_signup_password_strength(body.password)
        pwd_hash = hash_password(body.password)
    except (AuthError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    now_utc = datetime.now(timezone.utc)
    terms_accepted_at_utc = now_utc.isoformat()
    if body.termsAcceptedAt and body.termsAcceptedAt.strip():
        try:
            parsed_ts = datetime.fromisoformat(body.termsAcceptedAt.strip().replace("Z", "+00:00"))
            if parsed_ts.tzinfo is None:
                parsed_ts = parsed_ts.replace(tzinfo=timezone.utc)
            terms_accepted_at_utc = parsed_ts.astimezone(timezone.utc).isoformat()
        except ValueError:
            terms_accepted_at_utc = now_utc.isoformat()
    tenant = Tenant(
        id=uuid.uuid4(),
        name=shop_name,
        telebirr_account=body.telebirrAccount.strip() if body.telebirrAccount and body.telebirrAccount.strip() else None,
        cbe_account=body.cbeAccount.strip() if body.cbeAccount and body.cbeAccount.strip() else None,
        merchant_legal_name=body.merchantLegalName.strip() if body.merchantLegalName and body.merchantLegalName.strip() else owner_name,
        is_demo=False,
        created_at=now_utc,
    )
    session.add(tenant)
    session.flush()

    set_tenant(session, tenant.id)

    is_email = "@" in normalized
    owner = User(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        role="owner",
        display_name=owner_name,
        email=normalized if is_email else None,
        phone=None if is_email else normalized,
        password_hash=pwd_hash,
        is_active=True,
        created_at=now_utc,
    )
    session.add(owner)
    session.flush()

    create_warehouse(
        session,
        tenant_id=tenant.id,
        code="WH-MAIN",
        name=f"{shop_name} Main",
        is_primary=True,
    )

    append_event(
        session,
        tenant_id=tenant.id,
        event_type="shop.registered",
        aggregate_type="tenant",
        aggregate_id=tenant.id,
        actor_id=owner.id,
        payload={
            "shop_name": shop_name,
            "owner_identifier": normalized,
            "terms_accepted_at": terms_accepted_at_utc,
        },
    )

    _session, raw_token = create_user_session(
        session,
        user=owner,
        ip_address=client_ip,
        user_agent=user_agent,
    )
    session.commit()

    return AuthOut(
        ok=True,
        token=raw_token,
        user=_user_out(owner, shop_name),
    )
