"""Restaurant delivery tariffs and immutable area snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "restaurant_settings",
        sa.Column("delivery_pricing_mode", sa.String(10), nullable=False, server_default="FIXED"),
    )
    op.create_check_constraint("delivery_mode", "restaurant_settings", "delivery_pricing_mode IN ('FIXED', 'AREA')")
    op.create_table(
        "delivery_areas",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("fee", sa.Numeric(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("restaurant_id", "id"),
        sa.CheckConstraint("fee >= 0 AND fee <= 100000 AND fee = trunc(fee)", name="area_fee"),
        sa.CheckConstraint("sort_order >= 0", name="area_sort"),
    )
    op.create_index("ix_delivery_areas_list", "delivery_areas", ["restaurant_id", "is_active", "sort_order"])
    op.create_table(
        "delivery_area_translations",
        sa.Column("area_id", sa.Uuid(), sa.ForeignKey("delivery_areas.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("language_code", sa.String(35), sa.ForeignKey("languages.code"), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.CheckConstraint("btrim(name) <> ''", name="area_name"),
    )
    op.add_column("orders", sa.Column("delivery_area_id", sa.Uuid(), nullable=True))
    op.add_column("orders", sa.Column("delivery_area_name", sa.String(200), nullable=True))
    op.create_foreign_key(
        "fk_order_area", "orders", "delivery_areas", ["restaurant_id", "delivery_area_id"],
        ["restaurant_id", "id"],
    )
    op.create_check_constraint("order_area_snapshot", "orders", "(delivery_area_id IS NULL AND delivery_area_name IS NULL) OR (fulfillment_type = 'DELIVERY' AND delivery_area_id IS NOT NULL AND delivery_area_name IS NOT NULL)")


def downgrade() -> None:
    op.drop_constraint("order_area_snapshot", "orders", type_="check")
    op.drop_constraint("fk_order_area", "orders", type_="foreignkey")
    op.drop_column("orders", "delivery_area_name")
    op.drop_column("orders", "delivery_area_id")
    op.drop_table("delivery_area_translations")
    op.drop_table("delivery_areas")
    op.drop_constraint("delivery_mode", "restaurant_settings", type_="check")
    op.drop_column("restaurant_settings", "delivery_pricing_mode")
