import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.admin_auth import repository as repo
from app.modules.admin_auth.models import AdminSession, Credential, RefreshToken
from app.modules.admin_auth.schemas import AdminProfile, Login, PasswordChange, SessionView
from app.modules.admin_auth.security import (
    Identity,
    PasswordPool,
    digest,
    dummy_hash,
    hasher,
    invalid,
    issue,
    matches,
)
from app.modules.localization.service import preference


@dataclass(repr=False)
class Grant:
    view: SessionView
    sid: UUID
    access: str
    refresh: str


def profile(account: repo.Account, expires: datetime) -> SessionView:
    user = account.user
    return SessionView(
        user=AdminProfile(
            id=user.id,
            login=account.credential.login,
            admin_language_code=account.credential.admin_language_code,
            first_name=user.first_name,
            last_name=user.last_name,
        ),
        access_expires_at=expires,
        session_expires_at=account.session.expires_at,
    )


async def grant(db: AsyncSession, account: repo.Account, config: Settings) -> Grant:
    current = account.session
    now = datetime.now(UTC)
    access, identity = issue(current.user_id, current.id, current.expires_at, config, now)
    if identity.expires <= now:
        raise invalid()
    raw = secrets.token_urlsafe(32)
    db.add(RefreshToken(session_id=current.id, digest=digest(raw), issued_at=now))
    result = Grant(profile(account, identity.expires), current.id, access, raw)
    await db.commit()
    return result


async def login(
    db: AsyncSession,
    config: Settings,
    pool: PasswordPool,
    data: Login,
    source: str,
    previous: UUID | None,
) -> Grant:
    await repo.reserve(
        db,
        config,
        [
            ("ip", source, config.admin_login_ip_limit),
            ("login", data.login, config.admin_login_user_limit),
            ("pair", f"{source}/{data.login}", config.admin_login_pair_limit),
        ],
        config.admin_login_window_seconds,
    )
    query = select(Credential.user_id, Credential.password_hash, Credential.password_version).where(
        Credential.login == data.login
    )
    snapshot = (await db.execute(query)).one_or_none()
    await db.rollback()
    secret = data.password.get_secret_value()
    encoded = snapshot.password_hash if snapshot else dummy_hash()
    valid = await pool.run(lambda: matches(encoded, secret))
    denied = AppError(401, "INVALID_CREDENTIALS", "Неверный логин или пароль")
    if not valid or not snapshot:
        raise denied
    replacement = None
    if hasher.check_needs_rehash(encoded):
        replacement = await pool.run(lambda: hasher.hash(secret))
    locked = await repo.locked_user(db, snapshot.user_id)
    if not locked:
        raise denied
    user, credential = locked
    if credential.login != data.login or credential.password_version != snapshot.password_version:
        raise denied
    if replacement:
        credential.password_hash = replacement
    now = datetime.now(UTC)
    if previous:
        await db.execute(
            update(AdminSession)
            .where(AdminSession.id == previous, AdminSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="replaced")
        )
    session = AdminSession(
        id=uuid4(),
        user_id=user.id,
        password_version=credential.password_version,
        created_at=now,
        expires_at=now + timedelta(days=config.admin_session_ttl_days),
    )
    db.add(session)
    await db.flush()
    return await grant(db, repo.Account(user, credential, session), config)


async def rotate(db: AsyncSession, config: Settings, raw: str, uid: UUID, sid: UUID) -> Grant:
    locked = await repo.locked_user(db, uid)
    if not locked:
        raise invalid()
    user, credential = locked
    session = await db.get(AdminSession, sid, with_for_update=True, populate_existing=True)
    token = await db.scalar(
        select(RefreshToken)
        .where(RefreshToken.digest == digest(raw), RefreshToken.session_id == sid)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if (
        not session
        or not token
        or session.user_id != uid
        or session.revoked_at is not None
        or session.expires_at <= now
        or session.password_version != credential.password_version
    ):
        raise invalid()
    if token.consumed_at is not None:
        session.revoked_at = now
        session.revoke_reason = "reuse"
        await db.commit()
        raise invalid()
    token.consumed_at = now
    session.last_refreshed_at = now
    await db.flush()
    return await grant(db, repo.Account(user, credential, session), config)


async def logout(db: AsyncSession, sid: UUID) -> None:
    await db.execute(
        update(AdminSession)
        .where(AdminSession.id == sid, AdminSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC), revoke_reason="logout")
    )
    await db.commit()


async def change_password(
    db: AsyncSession,
    config: Settings,
    pool: PasswordPool,
    identity: Identity,
    data: PasswordChange,
) -> None:
    account = await repo.account(db, identity)
    encoded = account.credential.password_hash
    version = account.credential.password_version
    await repo.reserve(db, config, [("change", str(identity.uid), 5)], 900)
    current = data.current_password.get_secret_value()
    new = data.new_password.get_secret_value()
    if not await pool.run(lambda: matches(encoded, current)):
        raise AppError(403, "CURRENT_PASSWORD_INVALID", "Неверный текущий пароль")
    if current == new:
        raise AppError(422, "VALIDATION_ERROR", "Выберите другой пароль")
    replacement = await pool.run(lambda: hasher.hash(new))
    locked = await repo.locked_user(db, identity.uid)
    if not locked or locked[1].password_version != version:
        raise invalid()
    await repo.account(db, identity, lock=True)
    await repo.reset(db, locked[1], replacement)
    await db.commit()


async def language(db: AsyncSession, identity: Identity, code: str | None) -> SessionView:
    if await repo.locked_user(db, identity.uid) is None:
        raise invalid()
    account = await repo.account(db, identity, lock=True)
    account.credential.admin_language_code = await preference(db, code)
    result = profile(account, identity.expires)
    await db.commit()
    return result
