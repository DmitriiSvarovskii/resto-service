from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.users.models import User
from app.modules.users.schemas import TelegramUser


async def upsert_user(session: AsyncSession, data: TelegramUser) -> User:
    fields = data.model_dump(exclude={"telegram_id"})
    statement = insert(User).values(telegram_id=data.telegram_id, **fields)
    statement = statement.on_conflict_do_update(
        index_elements=[User.telegram_id], set_={**fields, "updated_at": func.now()}
    )
    result = statement.returning(User).execution_options(populate_existing=True)
    return (await session.scalars(result)).one()


async def by_id(session: AsyncSession, user_id: UUID) -> User | None:
    query = select(User).where(User.id == user_id).execution_options(populate_existing=True)
    return await session.scalar(query)
