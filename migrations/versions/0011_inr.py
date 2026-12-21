"""Relabel restaurant and order currency without converting monetary amounts."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

# Only the names of the whole-unit checks change. Keep the original expressions.
_AMOUNT_CHECKS = (
    ("orders", "orders_subtotal"),
    ("orders", "orders_delivery_fee"),
    ("orders", "orders_total"),
    ("order_items", "line_product_price"),
    ("order_items", "line_modifiers_total"),
    ("order_items", "line_unit_total"),
    ("order_items", "line_item_total"),
    ("order_item_modifiers", "option_price_delta"),
)


def _switch(*, reverse: bool) -> None:
    old, new = ("INR", "RUB") if reverse else ("RUB", "INR")
    old_suffix, new_suffix = ("whole", "rubles") if reverse else ("rubles", "whole")
    # Alembic's PostgreSQL transaction holds these locks through validation.
    op.execute(
        "LOCK TABLE restaurants, orders, order_items, order_item_modifiers "
        "IN ACCESS EXCLUSIVE MODE"
    )
    op.drop_constraint(f"{old.lower()}_only", "restaurants", type_="check")
    op.drop_constraint("order_currency", "orders", type_="check")
    op.alter_column("restaurants", "currency", existing_type=sa.String(3), server_default=new)

    for table in ("restaurants", "orders"):
        target = sa.table(table, sa.column("currency", sa.String(3)))
        op.execute(
            target.update()
            .where(target.c.currency == op.inline_literal(old))
            .values(currency=op.inline_literal(new))
        )

    op.create_check_constraint(f"{new.lower()}_only", "restaurants", f"currency = '{new}'")
    op.create_check_constraint("order_currency", "orders", f"currency = '{new}'")
    for table, stem in _AMOUNT_CHECKS:
        op.execute(
            f"ALTER TABLE {table} RENAME CONSTRAINT {stem}_{old_suffix} TO {stem}_{new_suffix}"
        )


def upgrade() -> None:
    _switch(reverse=False)


def downgrade() -> None:
    _switch(reverse=True)
