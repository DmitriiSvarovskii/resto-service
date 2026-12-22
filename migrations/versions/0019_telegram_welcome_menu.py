"""Private Telegram greeting and optional broadcast menu links."""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "notification_settings",
        sa.Column(
            "welcome_message",
            sa.String(4096),
            nullable=False,
            server_default="Привет, я помощник ресторана",
        ),
    )
    op.add_column("notification_settings", sa.Column("menu_url", sa.String(128), nullable=True))
    op.add_column(
        "broadcasts",
        sa.Column("menu_button", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("broadcasts", "menu_button")
    op.drop_column("notification_settings", "menu_url")
    op.drop_column("notification_settings", "welcome_message")
