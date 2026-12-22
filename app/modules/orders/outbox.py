"""Only database operations here. The worker owns all Telegram traffic."""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.orders.models import Order, TelegramDelivery
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.models import NotificationSettings


def recipients(settings: NotificationSettings) -> set[int]:
    if not settings.enabled:
        return set()
    chats = {
        int(str(g["chat_id"])) for g in settings.groups if g["active"] and g["kind"] == "admin"
    }
    chats.update(
        int(str(a["telegram_id"]))
        for a in settings.administrators
        if a["active"] and a["personal_notifications"]
    )
    return chats


async def enqueue(session: AsyncSession, order: Order) -> None:
    settings = await session.scalar(
        select(NotificationSettings).where(
            NotificationSettings.restaurant_id == order.restaurant_id, NotificationSettings.enabled
        )
    )
    if settings:
        session.add_all(
            [
                TelegramDelivery(
                    restaurant_id=order.restaurant_id,
                    order_id=order.id,
                    chat_id=chat,
                    due=now_utc(),
                )
                for chat in recipients(settings)
            ]
        )


async def refresh(session: AsyncSession, order: Order) -> None:
    await session.execute(
        update(TelegramDelivery)
        .where(
            TelegramDelivery.restaurant_id == order.restaurant_id,
            TelegramDelivery.order_id == order.id,
            TelegramDelivery.message_id.is_not(None) | TelegramDelivery.due.is_not(None),
        )
        .values(
            generation=TelegramDelivery.generation + 1,
            due=now_utc(),
            attempts=0,
            failure=None,
            prompt_id=None,
            page=0,
        )
        .execution_options(synchronize_session=False)
    )
