"""Users, restaurants and restaurant settings."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def timestamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("first_name", sa.String(256), nullable=False),
        sa.Column("last_name", sa.String(256)),
        sa.Column("username", sa.String(64)),
        sa.Column("phone", sa.String(16)),
        sa.Column("role", sa.String(8), nullable=False, server_default="CUSTOMER"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *timestamps(),
        sa.CheckConstraint("role IN ('CUSTOMER', 'ADMIN')", name="role"),
        sa.CheckConstraint("telegram_id > 0", name="positive_telegram_id"),
    )
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.String(2000)),
        sa.Column("address", sa.String(500)),
        sa.Column("phone", sa.String(16)),
        sa.Column("latitude", sa.Numeric()),
        sa.Column("longitude", sa.Numeric()),
        sa.Column("currency", sa.String(3), nullable=False, server_default="RUB"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *timestamps(),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        sa.CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="coordinate_pair"),
        sa.CheckConstraint("currency = 'RUB'", name="rub_only"),
    )
    op.create_table(
        "restaurant_settings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id"), nullable=False, unique=True
        ),
        sa.Column(
            "cancellation_timeout_seconds", sa.Integer(), nullable=False, server_default="300"
        ),
        sa.Column("delivery_fee", sa.Numeric(), nullable=False, server_default="200"),
        sa.Column(
            "minimum_delivery_order_amount", sa.Numeric(), nullable=False, server_default="1000"
        ),
        sa.Column("max_cart_items", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("max_cart_units", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("accepting_orders", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("delivery_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("dine_in_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        *timestamps(),
        sa.CheckConstraint("cancellation_timeout_seconds >= 0", name="valid_timeout"),
        sa.CheckConstraint("max_cart_items > 0 AND max_cart_units > 0", name="positive_limits"),
        sa.CheckConstraint(
            "delivery_fee >= 0 AND delivery_fee < 'Infinity'::numeric "
            "AND delivery_fee = trunc(delivery_fee)",
            name="whole_delivery_fee",
        ),
        sa.CheckConstraint(
            "minimum_delivery_order_amount >= 0 "
            "AND minimum_delivery_order_amount < 'Infinity'::numeric "
            "AND minimum_delivery_order_amount = trunc(minimum_delivery_order_amount)",
            name="whole_minimum",
        ),
    )


def downgrade() -> None:
    op.drop_table("restaurant_settings")
    op.drop_table("restaurants")
    op.drop_table("users")
