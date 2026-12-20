import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import DateTime, case, delete, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.admin_auth.models import AdminSession, AuthLimit, Credential, RefreshToken
from app.modules.admin_auth.security import Identity, bucket, digest, invalid
from app.modules.users.models import Role, User


@dataclass
class Account:
    user: User
    credential: Credential
    session: AdminSession


async def locked_user(db: AsyncSession, uid: UUID) -> tuple[User, Credential] | None:
    user = await db.get(User, uid, with_for_update=True, populate_existing=True)
    if user is None or not user.is_active or user.role != Role.ADMIN:
        return None
    credential = await db.get(Credential, uid, with_for_update=True, populate_existing=True)
    return (user, credential) if credential else None


async def account(db: AsyncSession, identity: Identity, *, lock: bool = False) -> Account:
    query = (
        select(User, Credential, AdminSession)
        .select_from(User)
        .join(Credential, Credential.user_id == User.id)
        .join(AdminSession, AdminSession.user_id == User.id)
        .where(User.id == identity.uid, AdminSession.id == identity.sid)
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update(read=True, of=AdminSession)
    row = (await db.execute(query)).one_or_none()
    if not row:
        raise invalid()
    user, credential, session = row
    if not user.is_active or user.role != Role.ADMIN:
        raise AppError(403, "ADMIN_REQUIRED", "Недостаточно прав")
    now = datetime.now(UTC)
    if (
        session.revoked_at is not None
        or session.expires_at <= now
        or session.password_version != credential.password_version
    ):
        raise invalid()
    if identity.expires <= now:
        raise AppError(401, "ADMIN_ACCESS_EXPIRED", "Срок доступа истёк")
    return Account(user, credential, session)


async def recheck(db: AsyncSession, uid: UUID) -> None:
    # Called after the existing domain and actor locks. Internal service calls have no HTTP session.
    identity = db.info.get("admin_identity")
    if identity is not None:
        if identity.uid != uid:
            raise invalid()
        await account(db, identity, lock=True)


async def lookup(db: AsyncSession, value: str) -> tuple[UUID, UUID] | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", value):
        return None
    query = (
        select(AdminSession.user_id, AdminSession.id)
        .join(RefreshToken, RefreshToken.session_id == AdminSession.id)
        .where(RefreshToken.digest == digest(value))
    )
    return (await db.execute(query)).tuples().one_or_none()


async def revoke(db: AsyncSession, uid: UUID, reason: str) -> None:
    await db.execute(
        update(AdminSession)
        .where(AdminSession.user_id == uid, AdminSession.revoked_at.is_(None))
        .values(revoked_at=func.clock_timestamp(), revoke_reason=reason)
    )


async def reset(db: AsyncSession, credential: Credential, encoded: str) -> None:
    credential.password_hash = encoded
    credential.password_version += 1
    credential.password_changed_at = datetime.now(UTC)
    await revoke(db, credential.user_id, "password")


async def reserve(
    db: AsyncSession,
    config: Settings,
    scopes: list[tuple[str, str, int]],
    seconds: int,
) -> None:
    """Commit attempts before doing expensive work, even on failed authentication."""
    now = func.clock_timestamp(type_=DateTime(timezone=True))
    interval = timedelta(seconds=seconds)
    expired = AuthLimit.window_start <= now - interval
    for scope, key, maximum in scopes:
        statement = insert(AuthLimit).values(
            scope=scope, bucket_digest=bucket(config, scope, key), window_start=now, attempts=1
        )
        statement = statement.on_conflict_do_update(
            index_elements=[AuthLimit.scope, AuthLimit.bucket_digest],
            set_={
                "window_start": case((expired, now), else_=AuthLimit.window_start),
                "attempts": case((expired, 1), else_=AuthLimit.attempts + 1),
                "blocked_until": case(
                    (expired, None),
                    (AuthLimit.attempts >= maximum, AuthLimit.window_start + interval),
                    else_=None,
                ),
            },
        )
        count = await db.scalar(statement.returning(AuthLimit.attempts))
        if count is not None and count > maximum:
            await db.commit()
            error = AppError(429, "AUTH_RATE_LIMITED", "Повторите позже")
            error.retry_after = seconds
            raise error
    await db.commit()


async def cleanup(db: AsyncSession) -> tuple[int, int]:
    now = func.clock_timestamp(type_=DateTime(timezone=True))
    expired = (
        select(AdminSession.id)
        .where(AdminSession.expires_at <= now)
        .limit(500)
        .with_for_update(skip_locked=True)
    )
    removed = await db.scalars(
        delete(AdminSession)
        .where(AdminSession.id.in_(expired))
        .returning(AdminSession.id)
        .execution_options(synchronize_session=False)
    )
    old = (
        select(AuthLimit.scope, AuthLimit.bucket_digest)
        .where(AuthLimit.window_start < now - timedelta(days=1))
        .limit(500)
        .with_for_update(skip_locked=True)
    )
    limits = await db.scalars(
        delete(AuthLimit)
        .where(tuple_(AuthLimit.scope, AuthLimit.bucket_digest).in_(old))
        .returning(AuthLimit.scope)
        .execution_options(synchronize_session=False)
    )
    return len(removed.all()), len(limits.all())
