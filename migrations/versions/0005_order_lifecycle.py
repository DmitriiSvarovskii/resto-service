"""Cancellation metadata, owner filters and one history row per reached status."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("cancelled_at", sa.DateTime(timezone=True)))
    op.add_column("orders", sa.Column("cancellation_reason", sa.String(500)))
    op.add_column("orders", sa.Column("rejection_reason", sa.String(500)))
    op.create_index(
        "ix_orders_owner_status",
        "orders",
        ["restaurant_id", "user_id", "status", "created_at", "id"],
    )
    op.create_index(
        "ix_orders_owner_mode",
        "orders",
        ["restaurant_id", "user_id", "fulfillment_type", "created_at", "id"],
    )
    op.create_unique_constraint(
        "uq_order_reached_status", "order_status_history", ["order_id", "new_status"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_order_reached_status", "order_status_history", type_="unique")
    op.drop_index("ix_orders_owner_mode", table_name="orders")
    op.drop_index("ix_orders_owner_status", table_name="orders")
    op.drop_column("orders", "rejection_reason")
    op.drop_column("orders", "cancellation_reason")
    op.drop_column("orders", "cancelled_at")
