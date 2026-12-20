"""Restaurant calendar and range indexes for analytics."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "restaurants",
        sa.Column("timezone", sa.String(255), nullable=False, server_default="Europe/Moscow"),
    )
    op.create_index("ix_orders_restaurant_created", "orders", ["restaurant_id", "created_at", "id"])
    op.create_index(
        "ix_history_completed_period",
        "order_status_history",
        ["restaurant_id", "created_at", "order_id"],
        postgresql_where=sa.text("new_status = 'COMPLETED'"),
    )


def downgrade() -> None:
    op.drop_index("ix_history_completed_period", table_name="order_status_history")
    op.drop_index("ix_orders_restaurant_created", table_name="orders")
    op.drop_column("restaurants", "timezone")
