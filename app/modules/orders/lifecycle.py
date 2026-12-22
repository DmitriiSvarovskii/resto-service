from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.admin_auth.repository import recheck
from app.modules.cart import repository as carts
from app.modules.orders import outbox, repository, transitions
from app.modules.orders.models import Fulfillment, Order, OrderStatusHistory, Status
from app.modules.orders.schemas import History, HistoryEntry, OrderPage, OrderView
from app.modules.users.models import User
from app.modules.users.service import active, require_admin


async def change_status(
    session: AsyncSession,
    actor_id: UUID,
    order_id: UUID,
    target: Status,
    *,
    admin: bool,
    comment: str | None = None,
) -> OrderView:
    """The outer caller owns the transaction. Admin operations require a fresh role check."""
    restaurant = await carts.get_restaurant(session)
    owner = None if admin else actor_id
    order = await repository.locked_order(session, restaurant.id, order_id, owner)
    if order is None:
        raise AppError(404, "ORDER_NOT_FOUND", "Заказ не найден")
    query = (
        select(User)
        .where(User.id == actor_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    actor = active(await session.scalar(query))
    if admin:
        require_admin(actor)
        await recheck(session, actor.id)
    await apply_transition(session, order, target, admin=admin, actor_id=actor.id, comment=comment)
    result = await repository.find(session, restaurant.id, order.user_id, order_id=order.id)
    assert result is not None
    return OrderView.model_validate(result)


async def apply_transition(
    session: AsyncSession,
    order: Order,
    target: Status,
    *,
    admin: bool,
    actor_id: UUID | None,
    comment: str | None,
    telegram_id: int | None = None,
    telegram_name: str | None = None,
) -> None:
    """Caller must authorize the actor and lock the scoped order before applying a change."""
    reason = (comment or "").strip() or None
    if reason and len(reason) > 500:
        raise AppError(422, "VALIDATION_ERROR", "Комментарий длиннее 500 символов")
    previous = Status(order.status)
    now = transitions.now_utc()
    transitions.validate(
        previous,
        target,
        Fulfillment(order.fulfillment_type),
        order.cancellation_deadline_at,
        now,
        admin=admin,
        comment=reason,
    )
    order.status = target
    order.updated_at = now
    if target == Status.CANCELLED:
        order.cancelled_at = now
        order.cancellation_reason = reason
    elif target == Status.REJECTED:
        order.rejection_reason = reason
    session.add(
        OrderStatusHistory(
            restaurant_id=order.restaurant_id,
            order_id=order.id,
            actor_user_id=actor_id,
            actor_telegram_id=telegram_id,
            actor_telegram_name=telegram_name,
            source="ADMIN" if admin else "CUSTOMER",
            previous_status=previous,
            new_status=target,
            comment=reason,
            created_at=now,
        )
    )
    await session.flush()
    await outbox.refresh(session, order)


async def history(session: AsyncSession, user_id: UUID, order_id: UUID) -> History:
    restaurant = await carts.get_restaurant(session)
    rows = await repository.history(session, restaurant.id, user_id, order_id)
    if not rows:
        raise AppError(404, "ORDER_NOT_FOUND", "Заказ не найден")
    public = {Status.CANCELLED, Status.REJECTED}
    return History(
        items=[
            HistoryEntry(
                previous_status=row.previous_status,
                new_status=row.new_status,
                source=row.source,
                comment=row.comment if row.new_status in public else None,
                created_at=row.created_at,
            )
            for row in rows
        ]
    )


async def list_orders(
    session: AsyncSession,
    user_id: UUID,
    status: Status | None,
    fulfillment_type: Fulfillment | None,
    page: int,
    page_size: int,
) -> OrderPage:
    restaurant = await carts.get_restaurant(session)
    return await repository.page_orders(
        session, restaurant.id, user_id, status, fulfillment_type, page, page_size
    )
