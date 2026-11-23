"""
app/kernel/persistent_rate_limit.py

Persistent rate limiting and account lockout stored in PostgreSQL.
Survives application restarts and works across multi-worker deployments.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kernel.events import append_event
from app.kernel.models import RateLimitBucket, User


class RateLimitExceededError(Exception):
    """Raised when rate limit is exceeded or resource is locked out."""


def is_account_locked_for_request(
    session: Session,
    *,
    user_id: uuid.UUID,
    client_ip: str,
    user_locked_until: datetime | None,
    failed_login_attempts: int,
) -> bool:
    """
    Evaluate whether a login request for a user from client_ip is locked out.
    Reconciles SEC-05 (per user and IP progressive lockout) with global administrative
    lockouts (lockout:user:{id} and user.locked_until).
    - If global lockout bucket `lockout:user:{id}` is active -> True for ALL IPs.
    - If per-(user, IP) bucket `login:account_ip:{user_id}:{client_ip}` is locked -> True for that IP.
    - If user.locked_until > now and was caused by an attacker on another IP -> False for this clean IP.
    - If user.locked_until > now and was set administratively (no other IP locked) -> True for ALL IPs.
    """
    now = datetime.now(timezone.utc)

    # 1. Check global user lockout bucket (locks all IPs)
    user_global_bucket = session.get(RateLimitBucket, f"lockout:user:{user_id}")
    if user_global_bucket and user_global_bucket.locked_until and user_global_bucket.locked_until > now:
        return True

    # 2. Check per-(user, IP) bucket for the requesting IP
    user_ip_key = f"login:account_ip:{user_id}:{client_ip}"
    user_ip_bucket = session.get(RateLimitBucket, user_ip_key)
    if user_ip_bucket and user_ip_bucket.locked_until and user_ip_bucket.locked_until > now:
        return True

    # 3. Check user.locked_until
    if user_locked_until is not None:
        lu = user_locked_until.replace(tzinfo=timezone.utc) if user_locked_until.tzinfo is None else user_locked_until
        if lu > now:
            # Check if this lockout was caused by a failed-login attack from a DIFFERENT IP
            other_locked_ip = session.execute(
                select(RateLimitBucket).where(
                    RateLimitBucket.key.like(f"login:account_ip:{user_id}:%"),
                    RateLimitBucket.key != user_ip_key,
                    RateLimitBucket.locked_until > now,
                )
            ).scalars().first()
            if other_locked_ip is not None:
                # Lockout originated from another attacking IP; do not penalize this legitimate IP (SEC-05)
                return False
            return True

    return False


def lock_user_globally(
    session: Session,
    *,
    user_id: uuid.UUID,
    duration_minutes: int = 60,
) -> None:
    """
    Explicitly activate a global account lockout across ALL IP addresses.
    This writes to the dedicated key `lockout:user:{user_id}` in RateLimitBucket
    and updates the User model's locked_until field.
    This is activated ONLY for administrative account quarantine or explicit admin lockouts.
    Failed logins from an external attacker IP NEVER activate `lockout:user:{id}`;
    failed logins activate ONLY `login:account_ip:{user_id}:{client_ip}` (SEC-05).
    """
    now = datetime.now(timezone.utc)
    until = now + timedelta(minutes=duration_minutes)

    key = f"lockout:user:{user_id}"
    bucket = session.get(RateLimitBucket, key)
    if not bucket:
        bucket = RateLimitBucket(
            key=key,
            attempts=1,
            first_attempt_at=now,
            last_attempt_at=now,
            locked_until=until,
        )
        session.add(bucket)
    else:
        bucket.locked_until = until
        bucket.last_attempt_at = now

    user = session.get(User, user_id)
    if user:
        user.locked_until = until

    session.flush()


def check_persistent_rate_limit(
    session: Session,
    *,
    key: str,
    max_requests: int,
    window_seconds: int = 60,
    lockout_seconds: int = 0,
) -> None:
    """
    Check and increment request count in PostgreSQL.
    Raises RateLimitExceededError if max_requests is exceeded within window.
    """
    now = datetime.now(timezone.utc)
    bucket = session.get(RateLimitBucket, key)

    if bucket:
        # Check active lockout
        if bucket.locked_until and bucket.locked_until > now:
            remaining = int((bucket.locked_until - now).total_seconds())
            raise RateLimitExceededError(
                f"Rate limit exceeded. Temporary lockout active for {remaining} seconds."
            )

        # Check if window expired
        window_cutoff = now - timedelta(seconds=window_seconds)
        if bucket.last_attempt_at < window_cutoff:
            bucket.attempts = 1
            bucket.first_attempt_at = now
            bucket.last_attempt_at = now
            bucket.locked_until = None
        else:
            if bucket.attempts >= max_requests:
                if lockout_seconds > 0:
                    bucket.locked_until = now + timedelta(seconds=lockout_seconds)
                session.flush()
                raise RateLimitExceededError("Too many requests. Please wait before trying again.")
            bucket.attempts += 1
            bucket.last_attempt_at = now
    else:
        bucket = RateLimitBucket(
            key=key,
            attempts=1,
            first_attempt_at=now,
            last_attempt_at=now,
            locked_until=None,
        )
        session.add(bucket)

    session.flush()


def check_user_soft_throttle(
    session: Session,
    *,
    failed_login_attempts: int,
) -> float:
    """
    Calculate progressive tarpit delay in seconds for distributed failed logins.
    Does NOT deny access or lock out the user.
    - < 5 failed attempts: 0.0s delay
    - 5 - 9 failed attempts: 0.2s delay
    - 10 - 14 failed attempts: 0.5s delay
    - 15+ failed attempts: 1.0s delay
    """
    if failed_login_attempts >= 15:
        return 1.0
    elif failed_login_attempts >= 10:
        return 0.5
    elif failed_login_attempts >= 5:
        return 0.2
    return 0.0


def record_failed_login(
    session: Session,
    *,
    user: User | None,
    ip_address: str,
    tenant_id: uuid.UUID | None = None,
    identifier: str | None = None,
) -> None:
    """
    Track consecutive failed login attempts on a user account and emit append-only audit event.
    SEC-05: Replaces blanket lockout with per-account-and-IP progressive delays:
      - 5 failures from an IP -> 1 minute lockout on that (user, IP) pair
      - 10 failures from an IP -> 15 minutes lockout on that (user, IP) pair
      - 15+ failures from an IP -> 60 minutes lockout on that (user, IP) pair
    External attacker IP cannot lock out legitimate user connecting from another IP.
    """
    now = datetime.now(timezone.utc)

    if user:
        user.failed_login_attempts += 1
        user_ip_key = f"login:account_ip:{user.id}:{ip_address}"
        ip_bucket = session.get(RateLimitBucket, user_ip_key)
        if not ip_bucket:
            ip_bucket = RateLimitBucket(
                key=user_ip_key,
                attempts=1,
                first_attempt_at=now,
                last_attempt_at=now,
                locked_until=None,
            )
            session.add(ip_bucket)
        else:
            ip_bucket.attempts += 1
            ip_bucket.last_attempt_at = now
            if ip_bucket.attempts >= 15:
                ip_bucket.locked_until = now + timedelta(minutes=60)
            elif ip_bucket.attempts >= 10:
                ip_bucket.locked_until = now + timedelta(minutes=15)
            elif ip_bucket.attempts >= 5:
                ip_bucket.locked_until = now + timedelta(minutes=1)

        if ip_bucket.locked_until:
            user.locked_until = ip_bucket.locked_until

        session.flush()

        append_event(
            session,
            tenant_id=user.tenant_id,
            event_type="auth.login_failure",
            aggregate_type="user",
            aggregate_id=user.id,
            actor_id=user.id,
            payload={
                "locked": bool(
                    (user.locked_until and user.locked_until > now)
                    or (ip_bucket.locked_until and ip_bucket.locked_until > now)
                ),
            },
        )

        # Owner Alert for distributed failed logins across multiple IPs (SEC-05)
        # Emits warning at 5, 10, 15 failed logins or every 5 attempts thereafter
        if user.failed_login_attempts >= 5 and user.failed_login_attempts % 5 == 0:
            alert_level = "CRITICAL" if user.failed_login_attempts >= 15 else "WARNING"
            append_event(
                session,
                tenant_id=user.tenant_id,
                event_type="auth.distributed_failed_logins_alert",
                aggregate_type="user",
                aggregate_id=user.id,
                actor_id=user.id,
                payload={
                    "user_id": str(user.id),
                    "email": user.email,
                    "failed_login_attempts": user.failed_login_attempts,
                    "last_ip": ip_address,
                    "alert_level": alert_level,
                    "message": f"Distributed brute-force alert: {user.failed_login_attempts} failed attempts recorded for user {user.email}.",
                },
            )
    else:
        # Unknown identifier: store in dedicated auth_failures table without tenant FK
        import hashlib
        import hmac
        from app.kernel.models import AuthFailure
        from app.settings import settings

        raw_id = identifier or "unknown"
        ident_hmac = hmac.new(
            settings.auth_log_key.encode("utf-8"),
            raw_id.strip().lower().encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        failure = AuthFailure(
            identifier_hmac=ident_hmac,
            ip_address=ip_address,
            failed_at=now,
        )
        session.add(failure)
        session.flush()


def record_successful_login(
    session: Session,
    *,
    user: User,
    ip_address: str,
) -> None:
    """Reset failed attempts and record successful login event."""
    user.failed_login_attempts = 0
    user.locked_until = None
    user_ip_key = f"login:account_ip:{user.id}:{ip_address}"
    bucket = session.get(RateLimitBucket, user_ip_key)
    if bucket:
        session.delete(bucket)
    u_bucket = session.get(RateLimitBucket, f"lockout:user:{user.id}")
    if u_bucket:
        session.delete(u_bucket)
    session.flush()

    append_event(
        session,
        tenant_id=user.tenant_id,
        event_type="auth.login_success",
        aggregate_type="user",
        aggregate_id=user.id,
        actor_id=user.id,
        payload={},
    )
