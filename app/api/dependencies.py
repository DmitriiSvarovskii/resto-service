from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_session
from app.modules.auth.service import verify_token
from app.modules.users.models import User
from app.modules.users.service import current, require_admin

Session = Annotated[AsyncSession, Depends(get_session)]


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


Config = Annotated[Settings, Depends(get_settings)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


async def get_current_user(session: Session, config: Config, bearer: Bearer) -> User:
    if not bearer:
        raise AppError(401, "AUTH_REQUIRED", "Требуется авторизация")
    return await current(session, verify_token(bearer.credentials, config))


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_admin(user: CurrentUser) -> User:
    return require_admin(user)
