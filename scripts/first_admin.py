import asyncio
from getpass import getpass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import build_engine
from app.modules.users.models import Role, User


async def promote(session: AsyncSession, telegram_id: int) -> None:
    async with session.begin():
        await session.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
        if await session.scalar(select(User.id).where(User.role == Role.ADMIN).limit(1)):
            raise SystemExit("Admin already exists")
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        if not user or not user.is_active:
            raise SystemExit("Active account required")
        user.role = Role.ADMIN


async def main() -> None:
    value = getpass("Verified Telegram ID: ")
    if not value.isascii() or not value.isdigit() or len(value) > 19 or not 0 < int(value) < 2**63:
        raise SystemExit("Invalid Telegram ID")
    if getpass("Repeat Telegram ID to confirm: ") != value:
        raise SystemExit("IDs do not match")
    engine = build_engine(Settings.for_write())
    try:
        async with AsyncSession(engine) as session:
            await promote(session, int(value))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
