from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.dependencies import Config, Session, get_admin
from app.core.errors import AppError, ErrorResponse
from app.modules.admin_auth import cookies, repository, service
from app.modules.admin_auth.schemas import Login, PasswordChange, SessionView
from app.modules.admin_auth.security import Identity, invalid
from app.modules.localization.schemas import Preference


def source(request: Request) -> str:
    if request.client is None:
        raise AppError(400, "SOURCE_REQUIRED", "Неизвестный источник")
    return request.client.host


def require_origin(request: Request, config: Config) -> None:
    cookies.check_origin(request, config)


def json_body(request: Request) -> None:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise AppError(415, "UNSUPPORTED_MEDIA_TYPE", "Требуется JSON")


router = APIRouter(prefix="/admin/auth", tags=["Admin authentication"])
write = [Depends(require_origin)]
body = [*write, Depends(json_body)]


async def context(request: Request, config: Config, session: Session) -> tuple[UUID, UUID] | None:
    raw = cookies.read(request, config, "refresh")
    target = await repository.lookup(session, raw) if raw else None
    try:
        access = cookies.access(request, config)
    except AppError:
        return target
    if target and target != (access.uid, access.sid):
        raise invalid()
    return access.uid, access.sid


@router.get("/csrf", status_code=204)
async def csrf(request: Request, config: Config, session: Session) -> Response:
    if "origin" in request.headers:
        cookies.check_origin(request, config)
    elif request.headers.get("sec-fetch-site") == "cross-site":
        raise AppError(403, "CSRF_FAILED", "Недопустимый источник")
    target = await context(request, config, session)
    response = Response(status_code=204)
    cookies.set_csrf(response, config, target[1] if target else None)
    return response


@router.post("/login", dependencies=body)
async def login(
    data: Login, request: Request, response: Response, config: Config, session: Session
) -> SessionView:
    target = await context(request, config, session)
    previous = target[1] if target else None
    cookies.check_csrf(request, config, previous)
    grant = await service.login(
        session, config, request.app.state.password_pool, data, source(request), previous
    )
    cookies.apply(response, config, grant)
    return grant.view


@router.post("/refresh", dependencies=write, response_model=SessionView)
async def refresh(
    request: Request, response: Response, config: Config, session: Session
) -> SessionView | JSONResponse:
    await repository.reserve(session, config, [("refresh", source(request), 60)], 60)
    raw = cookies.read(request, config, "refresh")
    target = await repository.lookup(session, raw) if raw else None
    if not target:
        raise invalid()
    cookies.check_csrf(request, config, target[1])
    try:
        grant = await service.rotate(session, config, raw, *target)
    except AppError as exc:
        if exc.status != 401:
            raise
        await session.rollback()
        failure = JSONResponse(ErrorResponse(error=exc.error).model_dump(), status_code=401)
        cookies.clear(failure, config)
        return failure
    cookies.apply(response, config, grant)
    return grant.view


@router.post("/logout", status_code=204, dependencies=write)
async def logout(request: Request, config: Config, session: Session) -> Response:
    target = await context(request, config, session)
    cookies.check_csrf(request, config, target[1] if target else None)
    if target:
        await service.logout(session, target[1])
    response = Response(status_code=204)
    cookies.clear(response, config)
    return response


@router.get("/me")
async def me(request: Request, config: Config, session: Session) -> SessionView:
    identity = cookies.access(request, config)
    account = await repository.account(session, identity)
    return service.profile(account, identity.expires)


@router.post("/change-password", status_code=204, dependencies=body)
async def change_password(
    data: PasswordChange, request: Request, config: Config, session: Session
) -> Response:
    identity: Identity = cookies.access(request, config)
    cookies.check_csrf(request, config, identity.sid)
    await service.change_password(session, config, request.app.state.password_pool, identity, data)
    response = Response(status_code=204)
    cookies.clear(response, config)
    return response


@router.patch("/me/language", dependencies=[*body, Depends(get_admin)])
async def language(data: Preference, session: Session) -> SessionView:
    return await service.language(session, session.info["admin_identity"], data.language_code)
