from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.modules.localization.models import Language


class Fulfillment(StrEnum):
    DELIVERY = "DELIVERY"
    DINE_IN = "DINE_IN"


class Status(StrEnum):
    NEW = "NEW"
    CONFIRMED = "CONFIRMED"
    PREPARING = "PREPARING"
    READY = "READY"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


ACTIVE_STATUSES = (
    Status.NEW,
    Status.CONFIRMED,
    Status.PREPARING,
    Status.READY,
    Status.OUT_FOR_DELIVERY,
)


def money(column: str, table: str) -> CheckConstraint:
    return CheckConstraint(
        f"{column} >= 0 AND {column} < 'Infinity'::numeric AND {column} = trunc({column})",
        name=f"{table}_{column}_whole",
    )


def status_check(column: str) -> CheckConstraint:
    values = ", ".join(f"'{status.value}'" for status in Status)
    return CheckConstraint(f"{column} IN ({values})", name=f"valid_{column}")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "delivery_area_id"],
            ["delivery_areas.restaurant_id", "delivery_areas.id"],
            name="fk_order_area",
        ),
        CheckConstraint(
            "(delivery_area_id IS NULL AND delivery_area_name IS NULL) OR "
            "(fulfillment_type = 'DELIVERY' AND "
            "delivery_area_id IS NOT NULL AND delivery_area_name IS NOT NULL)",
            name="order_area_snapshot",
        ),
        CheckConstraint("total <= 257000100000", name="cap_orders_total"),
        CheckConstraint("delivery_fee <= 100000", name="cap_orders_delivery_fee"),
        CheckConstraint("subtotal <= 257000000000", name="cap_orders_subtotal"),
        UniqueConstraint("restaurant_id", "order_number"),
        UniqueConstraint("restaurant_id", "id"),
        UniqueConstraint("restaurant_id", "user_id", "idempotency_key"),
        Index("ix_orders_restaurant_created", "restaurant_id", "created_at", "id"),
        Index("ix_orders_owner", "restaurant_id", "user_id", "created_at", "id"),
        Index("ix_orders_status", "restaurant_id", "status", "created_at", "id"),
        Index("ix_orders_owner_status", "restaurant_id", "user_id", "status", "created_at", "id"),
        Index(
            "ix_orders_owner_mode",
            "restaurant_id",
            "user_id",
            "fulfillment_type",
            "created_at",
            "id",
        ),
        status_check("status"),
        money("subtotal", "orders"),
        money("delivery_fee", "orders"),
        money("total", "orders"),
        CheckConstraint("total = subtotal + delivery_fee", name="order_sum"),
        CheckConstraint("currency = 'INR'", name="order_currency"),
        CheckConstraint("cancellation_deadline_at >= created_at", name="order_deadline"),
        CheckConstraint(
            "(fulfillment_type = 'DELIVERY' AND table_number IS NULL "
            "AND delivery_address IS NOT NULL AND btrim(delivery_address) <> '' "
            "AND delivery_latitude IS NOT NULL AND delivery_latitude BETWEEN -90 AND 90 "
            "AND delivery_longitude IS NOT NULL AND delivery_longitude BETWEEN -180 AND 180) "
            "OR (fulfillment_type = 'DINE_IN' AND delivery_fee = 0 "
            "AND delivery_address IS NULL AND courier_comment IS NULL "
            "AND delivery_latitude IS NULL AND delivery_longitude IS NULL)",
            name="order_fulfillment",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    checkout_language_code: Mapped[str | None] = mapped_column(
        String(35), ForeignKey(Language.code, ondelete="RESTRICT")
    )
    order_number: Mapped[int] = mapped_column(BigInteger, Identity())
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    fulfillment_type: Mapped[str] = mapped_column(String(16))
    customer_name: Mapped[str] = mapped_column(String(513))
    customer_phone: Mapped[str] = mapped_column(String(40))
    customer_comment: Mapped[str | None] = mapped_column(String(500))
    courier_comment: Mapped[str | None] = mapped_column(String(500))
    delivery_area_id: Mapped[UUID | None]
    delivery_area_name: Mapped[str | None] = mapped_column(String(200))
    delivery_address: Mapped[str | None] = mapped_column(String(500))
    delivery_latitude: Mapped[Decimal | None] = mapped_column(Numeric)
    delivery_longitude: Mapped[Decimal | None] = mapped_column(Numeric)
    table_number: Mapped[str | None] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    subtotal: Mapped[Decimal] = mapped_column(Numeric)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric)
    total: Mapped[Decimal] = mapped_column(Numeric)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    cancellation_deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), onupdate=func.now())
    items: Mapped[list["OrderItem"]] = relationship(lazy="raise", order_by="OrderItem.position")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("item_total <= 257000000000", name="cap_order_items_item_total"),
        CheckConstraint("unit_total <= 257000000", name="cap_order_items_unit_total"),
        CheckConstraint("modifiers_total <= 256000000", name="cap_order_items_modifiers_total"),
        CheckConstraint("product_price <= 1000000", name="cap_order_items_product_price"),
        CheckConstraint("quantity <= 1000", name="cap_order_items_quantity"),
        UniqueConstraint("restaurant_id", "id"),
        UniqueConstraint("order_id", "position"),
        ForeignKeyConstraint(["restaurant_id", "order_id"], ["orders.restaurant_id", "orders.id"]),
        ForeignKeyConstraint(
            ["restaurant_id", "product_id"], ["products.restaurant_id", "products.id"]
        ),
        Index("ix_order_product", "restaurant_id", "product_id"),
        CheckConstraint("quantity > 0", name="order_quantity"),
        money("product_price", "line"),
        money("modifiers_total", "line"),
        money("unit_total", "line"),
        money("item_total", "line"),
        CheckConstraint("unit_total = product_price + modifiers_total", name="unit_sum"),
        CheckConstraint("item_total = unit_total * quantity", name="line_sum"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID]
    order_id: Mapped[UUID]
    product_id: Mapped[UUID]
    product_name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int]
    position: Mapped[int]
    product_price: Mapped[Decimal] = mapped_column(Numeric)
    modifiers_total: Mapped[Decimal] = mapped_column(Numeric)
    unit_total: Mapped[Decimal] = mapped_column(Numeric)
    item_total: Mapped[Decimal] = mapped_column(Numeric)
    modifiers: Mapped[list["OrderItemModifier"]] = relationship(
        lazy="raise", order_by="OrderItemModifier.position"
    )


class OrderItemModifier(Base):
    __tablename__ = "order_item_modifiers"
    __table_args__ = (
        CheckConstraint("price_delta <= 1000000", name="cap_order_item_modifiers_price_delta"),
        UniqueConstraint("order_item_id", "modifier_id"),
        ForeignKeyConstraint(
            ["restaurant_id", "order_item_id"], ["order_items.restaurant_id", "order_items.id"]
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "modifier_id"], ["modifiers.restaurant_id", "modifiers.id"]
        ),
        Index("ix_order_modifier", "restaurant_id", "modifier_id"),
        money("price_delta", "option"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID]
    order_item_id: Mapped[UUID]
    modifier_id: Mapped[UUID]
    modifier_name: Mapped[str] = mapped_column(String(200))
    modifier_group_name: Mapped[str] = mapped_column(String(200))
    price_delta: Mapped[Decimal] = mapped_column(Numeric)
    position: Mapped[int]


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    __table_args__ = (
        ForeignKeyConstraint(["restaurant_id", "order_id"], ["orders.restaurant_id", "orders.id"]),
        UniqueConstraint("order_id", "new_status", name="uq_order_reached_status"),
        Index(
            "ix_history_completed_period",
            "restaurant_id",
            "created_at",
            "order_id",
            postgresql_where=text("new_status = 'COMPLETED'"),
        ),
        Index("ix_order_history", "order_id", "created_at"),
        status_check("previous_status"),
        status_check("new_status"),
        CheckConstraint("source IN ('CUSTOMER', 'ADMIN', 'SYSTEM')", name="history_source"),
        CheckConstraint("(previous_status IS NULL) = (new_status = 'NEW')", name="initial_status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID]
    order_id: Mapped[UUID]
    previous_status: Mapped[str | None] = mapped_column(String(32))
    new_status: Mapped[str] = mapped_column(String(32))
    actor_telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    actor_telegram_name: Mapped[str | None] = mapped_column(String(100))
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TelegramDelivery(Base):
    __tablename__ = "telegram_deliveries"
    __table_args__ = (
        ForeignKeyConstraint(["restaurant_id", "order_id"], ["orders.restaurant_id", "orders.id"]),
        UniqueConstraint("order_id", "chat_id", name="uq_order_chat"),
        Index("ix_telegram_due", "due", postgresql_where=text("due IS NOT NULL")),
        Index(
            "ix_telegram_prompt",
            "bot_id",
            "chat_id",
            "prompt_id",
            postgresql_where=text("prompt_id IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID]
    order_id: Mapped[UUID]
    chat_id: Mapped[int] = mapped_column(BigInteger)
    bot_id: Mapped[int | None] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)
    generation: Mapped[int] = mapped_column(default=0)
    failure: Mapped[str | None] = mapped_column(String(32))
    opened: Mapped[bool] = mapped_column(default=False)
    page: Mapped[int] = mapped_column(default=0)
    prompt_id: Mapped[int | None] = mapped_column(BigInteger)
    prompt_actor: Mapped[int | None] = mapped_column(BigInteger)
    prompt_target: Mapped[str | None] = mapped_column(String(32))
    prompt_status: Mapped[str | None] = mapped_column(String(32))
    prompt_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TelegramCursor(Base):
    __tablename__ = "telegram_cursors"

    bot_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    offset_id: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
