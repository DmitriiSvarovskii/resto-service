"""Persistent restaurant carts."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def timestamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_unique_constraint("uq_modifier_scope", "modifiers", ["restaurant_id", "id"])
    op.create_table(
        "carts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="0"),
        *timestamps(),
        sa.UniqueConstraint("user_id", "restaurant_id"),
        sa.UniqueConstraint("restaurant_id", "id"),
        sa.CheckConstraint("version >= 0", name="cart_version_valid"),
    )
    op.create_table(
        "cart_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("selection_key", sa.String(64), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_at_selection", sa.Numeric(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("restaurant_id", "id"),
        sa.UniqueConstraint("cart_id", "product_id", "selection_key"),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "cart_id"], ["carts.restaurant_id", "carts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "product_id"], ["products.restaurant_id", "products.id"]
        ),
        sa.CheckConstraint("quantity > 0", name="cart_positive_quantity"),
        sa.CheckConstraint(
            "unit_price_at_selection >= 0 AND unit_price_at_selection < 'Infinity'::numeric "
            "AND unit_price_at_selection = trunc(unit_price_at_selection)",
            name="cart_whole_reference_price",
        ),
    )
    op.create_index("ix_cart_product", "cart_items", ["restaurant_id", "product_id"])
    op.create_table(
        "cart_item_modifiers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("cart_item_id", sa.Uuid(), nullable=False),
        sa.Column("modifier_id", sa.Uuid(), nullable=False),
        sa.UniqueConstraint("cart_item_id", "modifier_id"),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "cart_item_id"],
            ["cart_items.restaurant_id", "cart_items.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "modifier_id"], ["modifiers.restaurant_id", "modifiers.id"]
        ),
    )
    op.create_index("ix_cart_modifier", "cart_item_modifiers", ["restaurant_id", "modifier_id"])


def downgrade() -> None:
    op.drop_table("cart_item_modifiers")
    op.drop_table("cart_items")
    op.drop_table("carts")
    op.drop_constraint("uq_modifier_scope", "modifiers", type_="unique")
