from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.localization.service import preference
from app.modules.users.models import Role, User
from app.modules.users.repository import by_id, upsert_user
from app.modules.users.schemas import ProfileUpdate, TelegramUser


def active(user: User | None) -> User:
    if user is None:
        raise AppError(401, "INVALID_TOKEN", "Пользователь не найден")
    if not user.is_active:
        raise AppError(403, "USER_INACTIVE", "Пользователь отключён")
    return user


async def login(session: AsyncSession, data: TelegramUser) -> User:
    async with session.begin():
        return active(await upsert_user(session, data))


async def current(session: AsyncSession, user_id: UUID) -> User:
    return active(await by_id(session, user_id))


def require_admin(user: User) -> User:
    if active(user).role != Role.ADMIN:
        raise AppError(403, "ADMIN_REQUIRED", "Недостаточно прав")
    return user


async def update_phone(session: AsyncSession, user: User, data: ProfileUpdate) -> User:
    user.phone = data.phone
    await session.commit()
    return user


async def update_language(session: AsyncSession, user: User, code: str | None) -> User:
    user.client_language_code = await preference(session, code)
    await session.commit()
    return user
