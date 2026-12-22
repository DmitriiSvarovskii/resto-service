from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CatalogEntry:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(server_default="0")
    is_active: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Category(CatalogEntry, Base):
    __mapper_args__ = {"eager_defaults": True}  # Return updated_at with the UPDATE.
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id"),
        ForeignKeyConstraint(
            ["restaurant_id", "parent_id"], ["categories.restaurant_id", "categories.id"]
        ),
        CheckConstraint("parent_id <> id", name="not_own_parent"),
        Index("ix_category_tree", "restaurant_id", "parent_id", "sort_order"),
    )

    parent_id: Mapped[UUID | None]
    description: Mapped[str | None] = mapped_column(String(2000))


class Product(CatalogEntry, Base):
    __mapper_args__ = {"eager_defaults": True}  # Return updated_at with the UPDATE.
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price <= 1000000", name="cap_products_price"),
        UniqueConstraint("restaurant_id", "id"),
        ForeignKeyConstraint(
            ["restaurant_id", "category_id"], ["categories.restaurant_id", "categories.id"]
        ),
        CheckConstraint("weight > 0", name="positive_weight"),
        CheckConstraint(
            "price >= 0 AND price < 'Infinity'::numeric AND price = trunc(price)",
            name="whole_price",
        ),
        Index("ix_product_category", "restaurant_id", "category_id", "sort_order"),
    )

    category_id: Mapped[UUID]
    description: Mapped[str | None] = mapped_column(String(2000))
    image_url: Mapped[str | None] = mapped_column(String(2048))
    weight: Mapped[int | None]
    price: Mapped[Decimal] = mapped_column(Numeric)
    is_available: Mapped[bool] = mapped_column(server_default=true())


class ModifierGroup(CatalogEntry, Base):
    __tablename__ = "modifier_groups"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id"),
        CheckConstraint(
            "min_selections >= 0 AND max_selections >= min_selections", name="selection_limits"
        ),
    )

    description: Mapped[str | None] = mapped_column(String(2000))
    min_selections: Mapped[int]
    max_selections: Mapped[int]


class Modifier(CatalogEntry, Base):
    __tablename__ = "modifiers"
    __table_args__ = (
        CheckConstraint("price_delta <= 1000000", name="cap_modifiers_price_delta"),
        UniqueConstraint("restaurant_id", "id", name="uq_modifier_scope"),
        ForeignKeyConstraint(
            ["restaurant_id", "modifier_group_id"],
            ["modifier_groups.restaurant_id", "modifier_groups.id"],
        ),
        CheckConstraint(
            "price_delta >= 0 AND price_delta < 'Infinity'::numeric "
            "AND price_delta = trunc(price_delta)",
            name="whole_delta",
        ),
        Index("ix_modifier_group", "restaurant_id", "modifier_group_id", "sort_order"),
    )

    modifier_group_id: Mapped[UUID]
    price_delta: Mapped[Decimal] = mapped_column(Numeric)
    is_available: Mapped[bool] = mapped_column(server_default=true())


class ProductModifierGroup(Base):
    __tablename__ = "product_modifier_groups"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "product_id"],
            ["products.restaurant_id", "products.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "modifier_group_id"],
            ["modifier_groups.restaurant_id", "modifier_groups.id"],
            ondelete="CASCADE",
        ),
        Index("ix_link_group", "restaurant_id", "modifier_group_id"),
    )

    restaurant_id: Mapped[UUID]
    product_id: Mapped[UUID] = mapped_column(primary_key=True)
    modifier_group_id: Mapped[UUID] = mapped_column(primary_key=True)
    sort_order: Mapped[int] = mapped_column(server_default="0")
