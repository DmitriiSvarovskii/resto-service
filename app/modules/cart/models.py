from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Cart(Timestamps, Base):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("user_id", "restaurant_id"),
        UniqueConstraint("restaurant_id", "id"),
        CheckConstraint("version >= 0", name="cart_version_valid"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    version: Mapped[int] = mapped_column(BigInteger, server_default="0")


class CartItem(Timestamps, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity <= 1000", name="cap_cart_items_quantity"),
        CheckConstraint(
            "unit_price_at_selection <= 257000000",
            name="cap_cart_items_unit_price_at_selection",
        ),
        UniqueConstraint("restaurant_id", "id"),
        UniqueConstraint("cart_id", "product_id", "selection_key"),
        ForeignKeyConstraint(
            ["restaurant_id", "cart_id"], ["carts.restaurant_id", "carts.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "product_id"], ["products.restaurant_id", "products.id"]
        ),
        CheckConstraint("quantity > 0", name="cart_positive_quantity"),
        CheckConstraint(
            "unit_price_at_selection >= 0 AND unit_price_at_selection < 'Infinity'::numeric "
            "AND unit_price_at_selection = trunc(unit_price_at_selection)",
            name="cart_whole_reference_price",
        ),
        Index("ix_cart_product", "restaurant_id", "product_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID]
    cart_id: Mapped[UUID]
    product_id: Mapped[UUID]
    selection_key: Mapped[str] = mapped_column(String(64))
    quantity: Mapped[int]
    unit_price_at_selection: Mapped[Decimal] = mapped_column(Numeric)


class CartItemModifier(Base):
    __tablename__ = "cart_item_modifiers"
    __table_args__ = (
        UniqueConstraint("cart_item_id", "modifier_id"),
        ForeignKeyConstraint(
            ["restaurant_id", "cart_item_id"],
            ["cart_items.restaurant_id", "cart_items.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "modifier_id"], ["modifiers.restaurant_id", "modifiers.id"]
        ),
        Index("ix_cart_modifier", "restaurant_id", "modifier_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID]
    cart_item_id: Mapped[UUID]
    modifier_id: Mapped[UUID]
