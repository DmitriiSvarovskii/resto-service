"""Per-recipient order outbox, bot offsets and Telegram audit identity."""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("order_status_history", sa.Column("actor_telegram_id", sa.BigInteger()))
    op.add_column("order_status_history", sa.Column("actor_telegram_name", sa.String(100)))
    op.create_table(
        "telegram_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("bot_id", sa.BigInteger()),
        sa.Column("message_id", sa.BigInteger()),
        sa.Column("due", sa.DateTime(timezone=True)),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("failure", sa.String(32)),
        sa.Column("opened", sa.Boolean(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("prompt_id", sa.BigInteger()),
        sa.Column("prompt_actor", sa.BigInteger()),
        sa.Column("prompt_target", sa.String(32)),
        sa.Column("prompt_status", sa.String(32)),
        sa.Column("prompt_until", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["restaurant_id", "order_id"], ["orders.restaurant_id", "orders.id"]),
        sa.UniqueConstraint("order_id", "chat_id", name="uq_order_chat"),
    )
    op.create_index("ix_telegram_due", "telegram_deliveries", ["due"],
                    postgresql_where=sa.text("due IS NOT NULL"))
    op.create_index("ix_telegram_prompt", "telegram_deliveries", ["bot_id", "chat_id", "prompt_id"],
                    postgresql_where=sa.text("prompt_id IS NOT NULL"))
    op.create_table(
        "telegram_cursors",
        sa.Column("bot_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("offset_id", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("telegram_cursors")
    op.drop_table("telegram_deliveries")
    op.drop_column("order_status_history", "actor_telegram_name")
    op.drop_column("order_status_history", "actor_telegram_id")
