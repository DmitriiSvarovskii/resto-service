"""Optional weekly hours and delivery estimate."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurant_settings", sa.Column("working_hours", JSONB(), nullable=True))
    op.add_column(
        "restaurant_settings", sa.Column("average_delivery_time_minutes", sa.Integer(), nullable=True)
    )
    op.create_check_constraint(
        "positive_delivery_minutes", "restaurant_settings",
        "average_delivery_time_minutes > 0",
    )
    op.create_check_constraint(
        "weekly_hours_length", "restaurant_settings",
        "jsonb_typeof(working_hours) = 'array' AND jsonb_array_length(working_hours) = 7",
    )


def downgrade() -> None:
    op.drop_constraint("weekly_hours_length", "restaurant_settings", type_="check")
    op.drop_constraint("positive_delivery_minutes", "restaurant_settings", type_="check")
    op.drop_column("restaurant_settings", "average_delivery_time_minutes")
    op.drop_column("restaurant_settings", "working_hours")
