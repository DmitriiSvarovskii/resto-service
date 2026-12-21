from typing import Annotated

from fastapi import Depends, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_session
from app.modules.admin_auth import cookies, repository
from app.modules.auth.service import verify_token
from app.modules.localization.request import negotiate
from app.modules.users.models import User
from app.modules.users.service import current

Session = Annotated[AsyncSession, Depends(get_session)]


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


Config = Annotated[Settings, Depends(get_settings)]
Bearer = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False, bearerFormat="JWT"))
]


async def get_current_user(session: Session, config: Config, bearer: Bearer) -> User:
    if not bearer:
        raise AppError(401, "AUTH_REQUIRED", "Требуется авторизация")
    user = await current(session, verify_token(bearer.credentials, config))
    if user.telegram_id is None:
        raise AppError(401, "INVALID_TOKEN", "Недействительный токен")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_admin(request: Request, session: Session, config: Config) -> User:
    identity = cookies.access(request, config)
    if request.headers.get("authorization"):
        raise AppError(400, "AUTH_AMBIGUOUS", "Используйте только cookie панели")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        cookies.check_csrf(request, config, identity.sid)
    account = await repository.account(session, identity)
    session.info["admin_identity"] = identity
    return account.user


async def localized(
    response: Response,
    session: Session,
    accept_language: Annotated[list[str] | None, Header(alias="Accept-Language")] = None,
) -> None:
    header = ",".join(accept_language or [])
    session.info["request_language"] = negotiate(header)
    response.headers.add_vary_header("Accept-Language")
