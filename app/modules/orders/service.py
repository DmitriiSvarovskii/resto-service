from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.cart import repository as carts
from app.modules.cart import service as cart_service
from app.modules.cart.schemas import CartView
from app.modules.localization.request import requested
from app.modules.orders import outbox, repository
from app.modules.orders.models import (
    Fulfillment,
    Order,
    OrderItem,
    OrderItemModifier,
    OrderStatusHistory,
    Status,
)
from app.modules.orders.pricing import calculate, confirm, fingerprint
from app.modules.orders.schemas import Delivery, DineIn, OrderView, Preview
from app.modules.restaurants.areas import available
from app.modules.restaurants.hours import status as hours_status
from app.modules.restaurants.models import RestaurantSettings
from app.modules.restaurants.schemas import AreaView
from app.modules.users.models import User
from app.modules.users.service import active


def customer_name(user: User) -> str:
    return " ".join(part.strip() for part in (user.first_name, user.last_name) if part).strip()


async def resolve_area(
    session: AsyncSession, settings: RestaurantSettings, mode: Fulfillment, area_id: UUID | None
) -> AreaView | None:
    if mode != Fulfillment.DELIVERY or settings.delivery_pricing_mode == "FIXED":
        if area_id is not None:
            raise AppError(409, "DELIVERY_AREA_UNAVAILABLE", "Проверьте условия доставки")
        return None
    if area_id is None:
        return None
    matches = await available(session, settings.restaurant_id, area_id)
    if not matches:
        raise AppError(409, "DELIVERY_AREA_UNAVAILABLE", "Район доставки недоступен")
    return matches[0]


async def preview(
    session: AsyncSession, user_id: UUID, mode: Fulfillment, area_id: UUID | None = None
) -> Preview:
    restaurant = await carts.lock_restaurant(session)
    cart = await carts.lock_cart(session, user_id, restaurant.id, create=False, write=False)
    state = await cart_service.view(session, restaurant, cart, translate=False)
    area = await resolve_area(session, restaurant.settings, mode, area_id)
    return calculate(state, restaurant.settings, mode, area)


async def detail(session: AsyncSession, user_id: UUID, order_id: UUID) -> OrderView:
    restaurant = await carts.get_restaurant(session)
    order = await repository.find(session, restaurant.id, user_id, order_id=order_id)
    if order is None:
        raise AppError(404, "ORDER_NOT_FOUND", "Заказ не найден")
    return OrderView.model_validate(order)


def replay(order: Order, digest: str) -> OrderView:
    if order.request_hash != digest:
        raise AppError(409, "IDEMPOTENCY_CONFLICT", "Ключ уже использован с другими данными")
    return OrderView.model_validate(order)


async def snapshots(session: AsyncSession, state: CartView) -> list[OrderItem]:
    ids = {option.id for item in state.items for option in item.selected_modifiers}
    groups = await repository.group_names(session, state.restaurant_id, ids)
    return [
        OrderItem(
            position=position,
            product_id=item.product_id,
            product_name=item.product_name,
            product_price=item.product_price,
            quantity=item.quantity,
            modifiers_total=item.modifiers_total,
            unit_total=item.unit_total,
            item_total=item.item_total,
            modifiers=[
                OrderItemModifier(
                    position=index,
                    modifier_id=option.id,
                    modifier_name=option.name,
                    modifier_group_name=groups[option.id],
                    price_delta=option.price_delta,
                )
                for index, option in enumerate(item.selected_modifiers)
            ],
        )
        for position, item in enumerate(state.items)
    ]


async def checkout(
    session: AsyncSession, user: User, data: Delivery | DineIn, key: str
) -> tuple[OrderView, bool]:
    restaurant = await carts.lock_restaurant(session)
    digest = fingerprint(data)
    existing = await repository.find(session, restaurant.id, user.id, key=key)
    if existing is not None:
        return replay(existing, digest), False

    cart = await carts.lock_cart(session, user.id, restaurant.id, create=False, write=True)
    # A concurrent checkout may have committed while this request waited for the cart.
    existing = await repository.find(session, restaurant.id, user.id, key=key)
    if existing is not None:
        return replay(existing, digest), False

    profile = (
        select(User)
        .where(User.id == user.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    user = active(await session.scalar(profile))
    state = await cart_service.view(session, restaurant, cart)
    area = await resolve_area(
        session,
        restaurant.settings,
        data.fulfillment_type,
        data.delivery_area_id if isinstance(data, Delivery) else None,
    )
    quote = calculate(state, restaurant.settings, data.fulfillment_type, area)
    confirm(data, state, quote)
    assert cart is not None
    lines = await snapshots(session, state)
    now = datetime.now(UTC)
    hours = hours_status(restaurant.settings.working_hours, restaurant.timezone, now)
    if hours is not None and hours.current is None:
        raise AppError(409, "RESTAURANT_CLOSED", "Ресторан закрыт")
    timeout = timedelta(seconds=restaurant.settings.cancellation_timeout_seconds)
    order = Order(
        restaurant_id=restaurant.id,
        user_id=user.id,
        idempotency_key=key,
        checkout_language_code=requested(session),
        request_hash=digest,
        status=Status.NEW,
        customer_name=customer_name(user),
        customer_phone=data.customer_phone,
        customer_comment=data.customer_comment,
        fulfillment_type=data.fulfillment_type,
        delivery_area_id=area.id if area else None,
        delivery_area_name=area.name if area else None,
        delivery_address=data.delivery_address if isinstance(data, Delivery) else None,
        delivery_latitude=data.delivery_latitude if isinstance(data, Delivery) else None,
        delivery_longitude=data.delivery_longitude if isinstance(data, Delivery) else None,
        courier_comment=data.courier_comment if isinstance(data, Delivery) else None,
        table_number=data.table_number if isinstance(data, DineIn) else None,
        currency=quote.currency,
        subtotal=quote.subtotal,
        delivery_fee=quote.delivery_fee,
        total=quote.total,
        cancellation_deadline_at=now + timeout,
        created_at=now,
        updated_at=now,
        items=lines,
    )
    user.phone = data.customer_phone
    session.add(order)
    await session.flush()
    session.add(
        OrderStatusHistory(
            restaurant_id=restaurant.id,
            order_id=order.id,
            previous_status=None,
            new_status=Status.NEW,
            actor_user_id=None,
            source="SYSTEM",
            created_at=now,
        )
    )
    await session.flush()
    await outbox.enqueue(session, order)
    await carts.clear(session, cart)
    cart.version += 1
    cart.updated_at = now
    await session.flush()
    return OrderView.model_validate(order), True
