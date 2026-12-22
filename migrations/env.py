import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from app.core.config import Settings
from app.db.base import Base
from app.db.session import build_engine
from app.modules.admin import broadcast_models  # noqa: F401
from app.modules.admin_auth import models as admin_models  # noqa: F401
from app.modules.cart import models as cart_models  # noqa: F401
from app.modules.catalog import models as catalog_models  # noqa: F401
from app.modules.localization import models as localization_models  # noqa: F401
from app.modules.orders import models as order_models  # noqa: F401
from app.modules.restaurants import models as restaurant_models  # noqa: F401
from app.modules.users import models as user_models  # noqa: F401

settings = Settings.for_write()


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = build_engine(settings)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=settings.connection_url(), target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(run_online())
