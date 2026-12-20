import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.admin_auth import accounts, repository, service
from app.modules.admin_auth.models import AdminSession, AuthLimit, Credential, RefreshToken
from app.modules.admin_auth.security import digest, hasher
from app.modules.auth.service import verify_token
from app.modules.users.models import Role, User

from .conftest import AUTH, ORIGIN, Store, csrf_headers, sign_in

pytestmark = pytest.mark.integration
ME = AUTH + "/me"
REFRESH = AUTH + "/refresh"
SETTINGS = "/api/v1/admin/settings"


def snapshot(client: AsyncClient) -> dict[str, str]:
    return {
        **csrf_headers(client),
        "Cookie": "; ".join(f"{key}={value}" for key, value in client.cookies.items()),
    }


async def test_login_and_logout(
    client: AsyncClient, store: Store, operator: dict[str, str]
) -> None:
    client.headers.pop("Authorization")
    await sign_in(client, operator | {"login": operator["login"].upper()})
    assert (await client.get(SETTINGS, headers=store.second)).status_code == 400
    access = client.cookies["resto_admin_access_dev"]
    wrong_channel = {"Authorization": f"Bearer {access}"}
    assert (await client.get("/api/v1/users/me", headers=wrong_channel)).status_code == 401
    current = (await client.get(ME)).json()
    assert current["user"]["login"] == operator["login"]
    assert (await client.get(SETTINGS)).status_code == 200
    assert (await client.get("/api/v1/users/me")).status_code == 401
    raw = client.cookies["resto_admin_refresh_dev"]
    query = select(RefreshToken).where(RefreshToken.digest == digest(raw))
    assert await store.session.scalar(query) is not None
    result = await client.post(REFRESH, headers=csrf_headers(client))
    assert result.status_code == 200
    assert result.json()["session_expires_at"] == current["session_expires_at"]
    assert client.cookies["resto_admin_refresh_dev"] != raw
    for header in result.headers.get_list("set-cookie"):
        if "csrf" not in header:
            assert "HttpOnly" in header and "SameSite=strict" in header
    assert "token" not in result.text and "password" not in result.text
    previous = snapshot(client)
    assert (await client.post(AUTH + "/logout", headers=csrf_headers(client))).status_code == 204
    assert (await client.get(ME, headers=previous)).status_code == 401
    assert (await client.post(AUTH + "/logout", headers=csrf_headers(client))).status_code == 204
    assert (await client.get(SETTINGS, headers=store.second)).status_code == 401


async def test_credentials_and_limits(client: AsyncClient, operator: dict[str, str]) -> None:
    await client.get(AUTH + "/csrf")
    path = AUTH + "/login"
    wrong = operator | {"password": uuid4().hex}
    unknown = operator | {"login": "unknown-" + operator["login"]}
    failure = await client.post(path, headers=csrf_headers(client), json=unknown)
    assert failure.status_code == 401
    for index in range(5):
        headers = csrf_headers(client) | {"X-Forwarded-For": f"192.0.2.{index}"}
        actual = await client.post(path, headers=headers, json=wrong)
        assert actual.status_code == 401 and actual.json() == failure.json()
    limited = await client.post(path, headers=csrf_headers(client), json=operator)
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


async def test_csrf(client: AsyncClient, operator: dict[str, str]) -> None:
    await client.get(AUTH + "/csrf")
    before = csrf_headers(client)
    for headers in ({}, {"Origin": ORIGIN}, before | {"Origin": "null"}):
        result = await client.post(AUTH + "/login", json=operator, headers=headers)
        assert result.status_code == 403
    client.headers.pop("Authorization")
    await sign_in(client, operator)
    for headers in (before, {"Origin": ORIGIN}, csrf_headers(client) | {"Origin": "null"}):
        assert (await client.post(REFRESH, headers=headers)).status_code == 403
        result = await client.patch(SETTINGS, headers=headers, json={"accepting_orders": True})
        assert result.status_code == 403
    assert (await client.get(ME)).status_code == 200


@pytest.mark.parametrize("concurrent", [False, True])
async def test_reuse(
    client: AsyncClient, operator: dict[str, str], application: FastAPI, concurrent: bool
) -> None:
    await sign_in(client, operator)
    original = snapshot(client)
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://test") as other:
        if concurrent:
            first, second = await asyncio.gather(
                client.post(REFRESH, headers=original), other.post(REFRESH, headers=original)
            )
        else:
            first = await client.post(REFRESH, headers=original)
            assert first.status_code == 200
            assert (await client.post(REFRESH, headers=csrf_headers(client))).status_code == 200
            second = await other.post(REFRESH, headers=original)
        assert sorted([first.status_code, second.status_code]) == [200, 401]
        winner = client if first.status_code == 200 else other
        assert (await winner.get(ME)).status_code == 401
        assert (await winner.post(REFRESH, headers=csrf_headers(winner))).status_code == 401


async def test_change_password(
    client: AsyncClient, operator: dict[str, str], application: FastAPI
) -> None:
    await sign_in(client, operator)
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://test") as other:
        await sign_in(other, operator)
        replacement = uuid4().hex
        result = await client.post(
            AUTH + "/change-password",
            headers=csrf_headers(client),
            json={"current_password": operator["password"], "new_password": replacement},
        )
        assert result.status_code == 204
        assert (await other.get(ME)).status_code == 401
        assert (await other.post(REFRESH, headers=csrf_headers(other))).status_code == 401
        old = await client.post(AUTH + "/login", headers=csrf_headers(client), json=operator)
        assert old.status_code == 401
        await sign_in(client, operator | {"password": replacement})


@pytest.mark.parametrize("action", ["disable", "demote", "reset-password", "revoke-sessions"])
async def test_revoke(
    client: AsyncClient, store: Store, operator: dict[str, str], action: str
) -> None:
    await sign_in(client, operator)
    uid = UUID((await client.get(ME)).json()["user"]["id"])
    db = store.session
    if action in {"disable", "demote"}:
        change = update(User).where(User.id == uid)
        values = {"role": Role.CUSTOMER} if action == "demote" else {"is_active": False}
        await db.execute(change.values(**values))
        await db.commit()
        await db.execute(change.values(role=Role.ADMIN, is_active=True))
    else:
        encoded = await asyncio.to_thread(hasher.hash, uuid4().hex)
        await accounts.manage(db, action, uid=uid, encoded=encoded)
    await db.commit()
    assert (await client.get(ME)).status_code == 401
    assert (await client.post(REFRESH, headers=csrf_headers(client))).status_code == 401


async def test_expiry(client: AsyncClient, operator: dict[str, str], store: Store) -> None:
    await sign_in(client, operator)
    uid = UUID((await client.get(ME)).json()["user"]["id"])
    expired = datetime.now(UTC) - timedelta(minutes=1)
    await store.session.execute(
        update(AdminSession)
        .where(AdminSession.user_id == uid)
        .values(created_at=expired - timedelta(days=7), expires_at=expired)
    )
    await store.session.commit()
    assert (await client.get(ME)).status_code == 401
    assert (await client.post(REFRESH, headers=csrf_headers(client))).status_code == 401


async def test_last_admin_race(
    store: Store, application: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = store.session
    ids: list[UUID] = []
    original = accounts.administrators

    async def scoped(session: AsyncSession) -> list[tuple[UUID, str | None, bool]]:
        return [row for row in await original(session) if row[0] in ids]

    monkeypatch.setattr(accounts, "administrators", scoped)
    encoded = await asyncio.to_thread(hasher.hash, uuid4().hex)
    for operation in ("create-first", "create"):
        uid = await accounts.manage(
            db, operation, first_name="Standalone", login=uuid4().hex, encoded=encoded
        )
        ids.append(uid)
    await db.commit()

    async def disable(uid: UUID) -> bool:
        try:
            async with application.state.sessions() as session, session.begin():
                await accounts.manage(session, "deactivate", uid=uid)
            return True
        except ValueError as exc:
            assert "last active" in str(exc)
            return False

    try:
        assert sorted(await asyncio.gather(*(disable(uid) for uid in ids))) == [False, True]
        rows = await scoped(db)
        assert sum(active for _, _, active in rows) == 1
        for uid in ids:
            user = await db.get(User, uid)
            assert user is not None and user.telegram_id is None
        inactive = next(uid for uid, _, active in rows if not active)
        await accounts.manage(db, "activate", uid=inactive)
        await db.commit()
        assert all(active for _, _, active in await scoped(db))
    finally:
        await db.rollback()
        await db.execute(delete(Credential).where(Credential.user_id.in_(ids)))
        await db.execute(delete(User).where(User.id.in_(ids)))
        await db.commit()


async def test_refresh_after_operator_revocation(
    store: Store, operator: dict[str, str], client: AsyncClient
) -> None:
    await sign_in(client, operator)
    uid = UUID((await client.get(ME)).json()["user"]["id"])
    db = store.session
    await db.execute(select(User.id).where(User.id == uid).with_for_update())
    pending = asyncio.create_task(client.post(REFRESH, headers=csrf_headers(client)))
    try:
        async with asyncio.timeout(4):
            while not await db.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                    "WHERE pg_backend_pid() = ANY(pg_blocking_pids(pid)))"
                )
            ):
                await db.execute(text("SELECT pg_stat_clear_snapshot()"))
                await asyncio.sleep(0.01)
        await repository.revoke(db, uid, "operator")
        await db.commit()
    finally:
        await db.rollback()
        response = await pending
    assert response.status_code == 401
    assert (await client.get(ME)).status_code == 401


async def test_attach_once(store: Store, settings: Settings) -> None:
    uid = verify_token(store.second["Authorization"].split()[1], settings)
    db = store.session
    await db.execute(update(User).where(User.id == uid).values(role=Role.ADMIN))
    encoded = await asyncio.to_thread(hasher.hash, uuid4().hex)
    login = uuid4().hex
    await accounts.manage(db, "attach", uid=uid, login=login.upper(), encoded=encoded)
    await db.commit()
    credential = await db.get(Credential, uid)
    assert credential is not None and credential.login == login
    with pytest.raises(ValueError):
        await accounts.manage(db, "attach", uid=uid, login=login, encoded=encoded)
    await db.rollback()


async def test_refresh_rollback(
    client: AsyncClient, operator: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    await sign_in(client, operator)
    previous = snapshot(client)

    async def fail(*args: object) -> None:
        raise RuntimeError("Simulated failure before rotation commit")

    with monkeypatch.context() as patch:
        patch.setattr(service, "grant", fail)
        response = await client.post(REFRESH, headers=previous)
        assert response.status_code == 500
    assert (await client.post(REFRESH, headers=previous)).status_code == 200


async def test_cleanup_isolated(store: Store) -> None:
    db = store.session
    try:
        for table in ("admin_sessions", "admin_auth_limits"):
            await db.execute(text(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)"))
        now = datetime.now(UTC)
        for days in (-2, 2):
            db.add(
                AdminSession(
                    id=uuid4(),
                    user_id=uuid4(),
                    password_version=1,
                    created_at=now - timedelta(days=4),
                    expires_at=now + timedelta(days=days),
                )
            )
            db.add(
                AuthLimit(
                    scope="ip",
                    bucket_digest=digest(str(days)),
                    attempts=1,
                    window_start=now + timedelta(days=days),
                )
            )
        await db.flush()
        assert await repository.cleanup(db) == (1, 1)
        assert await repository.cleanup(db) == (0, 0)
        live = await db.scalar(select(AdminSession.id))
        assert live is not None
        db.add_all(
            AdminSession(
                id=uuid4(),
                user_id=uuid4(),
                password_version=1,
                created_at=now - timedelta(days=4),
                expires_at=now - timedelta(days=1),
            )
            for _ in range(501)
        )
        await db.flush()
        assert await repository.cleanup(db) == (500, 0)
        assert await repository.cleanup(db) == (1, 0)
        assert (await db.scalars(select(AdminSession.id))).all() == [live]
    finally:
        await db.rollback()


async def test_standalone_login(
    store: Store, client: AsyncClient, operator: dict[str, str], settings: Settings
) -> None:
    db = store.session
    uid = verify_token(store.second["Authorization"].split()[1], settings)
    await db.execute(update(User).where(User.id == uid).values(telegram_id=None))
    await db.commit()
    assert (await client.get("/api/v1/users/me", headers=store.second)).status_code == 401
    client.headers.pop("Authorization")
    await sign_in(client, operator)
    profile = (await client.get(ME)).json()["user"]
    assert profile["id"] == str(uid)
    assert "telegram_id" not in profile
    assert (await client.get(SETTINGS)).status_code == 200


async def test_logout_without_access(client: AsyncClient, operator: dict[str, str]) -> None:
    await sign_in(client, operator)
    previous = snapshot(client)
    del client.cookies["resto_admin_access_dev"]
    assert (await client.get(AUTH + "/csrf")).status_code == 204
    response = await client.post(AUTH + "/logout", headers=csrf_headers(client))
    assert response.status_code == 204
    assert (await client.get(ME, headers=previous)).status_code == 401
    assert (await client.post(REFRESH, headers=previous)).status_code == 401


async def test_logout_context_mismatch(
    client: AsyncClient, operator: dict[str, str], application: FastAPI
) -> None:
    await sign_in(client, operator)
    original = snapshot(client)
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://test") as other:
        await sign_in(other, operator)
        name = "resto_admin_refresh_dev"
        cookie = original["Cookie"].replace(client.cookies[name], other.cookies[name])
        mixed = original | {"Cookie": cookie}
        result = await client.post(AUTH + "/logout", headers=mixed)
        assert result.status_code == 401
        assert "set-cookie" not in result.headers
        assert (await client.get(ME)).status_code == 200
        assert (await other.get(ME)).status_code == 200


async def test_logout_during_rotation(
    client: AsyncClient, operator: dict[str, str], application: FastAPI
) -> None:
    await sign_in(client, operator)
    original = snapshot(client)
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://test") as other:
        rotated, ended = await asyncio.gather(
            client.post(REFRESH, headers=original),
            other.post(AUTH + "/logout", headers=original),
        )
        assert ended.status_code == 204
        assert rotated.status_code in (200, 401)
        assert (await other.get(ME, headers=original)).status_code == 401
        if rotated.status_code == 200:
            assert (await client.get(ME)).status_code == 401
            assert (await client.post(REFRESH, headers=csrf_headers(client))).status_code == 401


async def test_sensitive_actions_require_csrf_and_origin(
    client: AsyncClient, operator: dict[str, str]
) -> None:
    await sign_in(client, operator)
    body = {"current_password": operator["password"], "new_password": uuid4().hex}
    for headers in ({"Origin": ORIGIN}, csrf_headers(client) | {"Origin": "null"}):
        result = await client.post(AUTH + "/change-password", headers=headers, json=body)
        assert result.status_code == 403
        assert (await client.post(AUTH + "/logout", headers=headers)).status_code == 403
    assert (await client.get(ME)).status_code == 200


async def test_password_change_rollback(
    client: AsyncClient, operator: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    await sign_in(client, operator)
    reset = repository.reset

    async def fail(db: AsyncSession, credential: Credential, encoded: str) -> None:
        await reset(db, credential, encoded)
        await db.flush()
        raise OperationalError("simulated", {}, Exception())

    monkeypatch.setattr(repository, "reset", fail)
    result = await client.post(
        AUTH + "/change-password",
        headers=csrf_headers(client),
        json={"current_password": operator["password"], "new_password": uuid4().hex},
    )
    assert result.status_code == 503
    assert result.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "set-cookie" not in result.headers
    assert (await client.get(ME)).status_code == 200
    await sign_in(client, operator)


async def test_concurrent_login_limit(
    application: FastAPI, settings: Settings, operator: dict[str, str]
) -> None:
    async def reserve() -> int:
        async with application.state.sessions() as db:
            try:
                await repository.reserve(db, settings, [("login", operator["login"], 1)], 60)
            except AppError as exc:
                assert exc.error.code == "AUTH_RATE_LIMITED"
                assert exc.retry_after == 60
                return exc.status
            return 200

    assert sorted(await asyncio.gather(reserve(), reserve())) == [200, 429]
