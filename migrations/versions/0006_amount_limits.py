"""Bound whole-ruble amounts without rescaling existing data."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

LIMITS = (
    ("restaurant_settings", "delivery_fee", 100_000),
    ("restaurant_settings", "minimum_delivery_order_amount", 1_000_000),
    ("restaurant_settings", "max_cart_items", 500),
    ("restaurant_settings", "max_cart_units", 1_000),
    ("products", "price", 1_000_000),
    ("modifiers", "price_delta", 1_000_000),
    ("cart_items", "unit_price_at_selection", 257_000_000),
    ("cart_items", "quantity", 1_000),
    ("orders", "subtotal", 257_000_000_000),
    ("orders", "delivery_fee", 100_000),
    ("orders", "total", 257_000_100_000),
    ("order_items", "quantity", 1_000),
    ("order_items", "product_price", 1_000_000),
    ("order_items", "modifiers_total", 256_000_000),
    ("order_items", "unit_total", 257_000_000),
    ("order_items", "item_total", 257_000_000_000),
    ("order_item_modifiers", "price_delta", 1_000_000),
)


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT cart_id FROM cart_items GROUP BY cart_id
                HAVING count(*) > 500 OR sum(quantity) > 1000
            ) OR EXISTS (
                SELECT cart_item_id FROM cart_item_modifiers GROUP BY cart_item_id
                HAVING count(*) > 256
            ) OR EXISTS (
                SELECT product_id FROM product_modifier_groups GROUP BY product_id
                HAVING count(*) > 256
            ) THEN
                RAISE EXCEPTION 'Existing cart or configuration exceeds revision 0006 limits';
            END IF;
        END $$;
    """)
    for table, column, maximum in LIMITS:
        op.create_check_constraint(f"cap_{table}_{column}", table, f"{column} <= {maximum}")


def downgrade() -> None:
    for table, column, _ in reversed(LIMITS):
        op.drop_constraint(f"cap_{table}_{column}", table, type_="check")
