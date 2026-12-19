"""Checkout and permanent order snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def money(column: str, table: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        f"{column} >= 0 AND {column} < 'Infinity'::numeric AND {column} = trunc({column})",
        name=f"{table}_{column}_rubles",
    )


def status_check(column: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        f"{column} IN ('NEW', 'CONFIRMED', 'PREPARING', 'READY', "
        "'OUT_FOR_DELIVERY', 'COMPLETED', 'CANCELLED', 'REJECTED')",
        name=f"valid_{column}",
    )


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_number", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("fulfillment_type", sa.String(16), nullable=False),
        sa.Column("customer_name", sa.String(513), nullable=False),
        sa.Column("customer_phone", sa.String(16), nullable=False),
        sa.Column("customer_comment", sa.String(500)),
        sa.Column("courier_comment", sa.String(500)),
        sa.Column("delivery_address", sa.String(500)),
        sa.Column("delivery_latitude", sa.Numeric()),
        sa.Column("delivery_longitude", sa.Numeric()),
        sa.Column("table_number", sa.String(20)),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("subtotal", sa.Numeric(), nullable=False),
        sa.Column("delivery_fee", sa.Numeric(), nullable=False),
        sa.Column("total", sa.Numeric(), nullable=False),
        sa.Column("cancellation_deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("restaurant_id", "order_number"),
        sa.UniqueConstraint("restaurant_id", "id"),
        sa.UniqueConstraint("restaurant_id", "user_id", "idempotency_key"),
        status_check("status"),
        money("subtotal", "orders"),
        money("delivery_fee", "orders"),
        money("total", "orders"),
        sa.CheckConstraint("total = subtotal + delivery_fee", name="order_sum"),
        sa.CheckConstraint("currency = 'RUB'", name="order_currency"),
        sa.CheckConstraint("cancellation_deadline_at >= created_at", name="order_deadline"),
        sa.CheckConstraint(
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
    op.create_index("ix_orders_owner", "orders", ["restaurant_id", "user_id", "created_at", "id"])
    op.create_index("ix_orders_status", "orders", ["restaurant_id", "status", "created_at", "id"])
    op.create_table(
        "order_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("product_price", sa.Numeric(), nullable=False),
        sa.Column("modifiers_total", sa.Numeric(), nullable=False),
        sa.Column("unit_total", sa.Numeric(), nullable=False),
        sa.Column("item_total", sa.Numeric(), nullable=False),
        sa.UniqueConstraint("restaurant_id", "id"),
        sa.UniqueConstraint("order_id", "position"),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "order_id"], ["orders.restaurant_id", "orders.id"]
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "product_id"], ["products.restaurant_id", "products.id"]
        ),
        sa.CheckConstraint("quantity > 0", name="order_quantity"),
        money("product_price", "line"),
        money("modifiers_total", "line"),
        money("unit_total", "line"),
        money("item_total", "line"),
        sa.CheckConstraint("unit_total = product_price + modifiers_total", name="unit_sum"),
        sa.CheckConstraint("item_total = unit_total * quantity", name="line_sum"),
    )
    op.create_index("ix_order_product", "order_items", ["restaurant_id", "product_id"])
    op.create_table(
        "order_item_modifiers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("order_item_id", sa.Uuid(), nullable=False),
        sa.Column("modifier_id", sa.Uuid(), nullable=False),
        sa.Column("modifier_name", sa.String(200), nullable=False),
        sa.Column("modifier_group_name", sa.String(200), nullable=False),
        sa.Column("price_delta", sa.Numeric(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("order_item_id", "modifier_id"),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "order_item_id"], ["order_items.restaurant_id", "order_items.id"]
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "modifier_id"], ["modifiers.restaurant_id", "modifiers.id"]
        ),
        money("price_delta", "option"),
    )
    op.create_index("ix_order_modifier", "order_item_modifiers", ["restaurant_id", "modifier_id"])
    op.create_table(
        "order_status_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(32)),
        sa.Column("new_status", sa.String(32), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("comment", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "order_id"], ["orders.restaurant_id", "orders.id"]
        ),
        status_check("previous_status"),
        status_check("new_status"),
        sa.CheckConstraint("source IN ('CUSTOMER', 'ADMIN', 'SYSTEM')", name="history_source"),
        sa.CheckConstraint(
            "(previous_status IS NULL) = (new_status = 'NEW')", name="initial_status"
        ),
    )
    op.create_index("ix_order_history", "order_status_history", ["order_id", "created_at"])


def downgrade() -> None:
    op.drop_table("order_status_history")
    op.drop_table("order_item_modifiers")
    op.drop_table("order_items")
    op.drop_table("orders")
