"""Restaurant catalog."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def entry() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(True), nullable=False, server_default=sa.func.now()),
    ]


def relation(column: str, table: str, cascade: bool = False) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["restaurant_id", column],
        [f"{table}.restaurant_id", f"{table}.id"],
        ondelete="CASCADE" if cascade else None,
    )


def upgrade() -> None:
    op.create_table(
        "categories",
        *entry(),
        sa.Column("parent_id", sa.Uuid()),
        sa.Column("description", sa.String(2000)),
        sa.Column("image_url", sa.String(2048)),
        sa.UniqueConstraint("restaurant_id", "id"),
        relation("parent_id", "categories"),
        sa.CheckConstraint("parent_id <> id", name="not_own_parent"),
    )
    op.create_index("ix_category_tree", "categories", ["restaurant_id", "parent_id", "sort_order"])
    op.execute("""
        CREATE FUNCTION check_category_tree() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM id FROM restaurants WHERE id = NEW.restaurant_id FOR NO KEY UPDATE;
            IF EXISTS (
                WITH RECURSIVE ancestors AS (
                    SELECT id, parent_id FROM categories
                    WHERE restaurant_id = NEW.restaurant_id AND id = NEW.parent_id
                    UNION
                    SELECT c.id, c.parent_id FROM categories c
                    JOIN ancestors a ON a.parent_id = c.id
                    WHERE c.restaurant_id = NEW.restaurant_id
                )
                SELECT 1 FROM ancestors WHERE id = NEW.id
            ) THEN
                RAISE EXCEPTION 'Category cycle' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER validate_category_tree
        AFTER INSERT OR UPDATE OF parent_id, restaurant_id, id ON categories
        FOR EACH ROW EXECUTE FUNCTION check_category_tree()
    """)
    op.create_table(
        "products",
        *entry(),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.String(2000)),
        sa.Column("image_url", sa.String(2048)),
        sa.Column("weight", sa.Integer()),
        sa.Column("price", sa.Numeric(), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("restaurant_id", "id"),
        relation("category_id", "categories"),
        sa.CheckConstraint("weight > 0", name="positive_weight"),
        sa.CheckConstraint(
            "price >= 0 AND price < 'Infinity'::numeric AND price = trunc(price)",
            name="whole_price",
        ),
    )
    op.create_index(
        "ix_product_category", "products", ["restaurant_id", "category_id", "sort_order"]
    )
    op.create_table(
        "modifier_groups",
        *entry(),
        sa.Column("description", sa.String(2000)),
        sa.Column("min_selections", sa.Integer(), nullable=False),
        sa.Column("max_selections", sa.Integer(), nullable=False),
        sa.UniqueConstraint("restaurant_id", "id"),
        sa.CheckConstraint(
            "min_selections >= 0 AND max_selections >= min_selections", name="selection_limits"
        ),
    )
    op.create_table(
        "modifiers",
        *entry(),
        sa.Column("modifier_group_id", sa.Uuid(), nullable=False),
        sa.Column("price_delta", sa.Numeric(), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        relation("modifier_group_id", "modifier_groups"),
        sa.CheckConstraint(
            "price_delta >= 0 AND price_delta < 'Infinity'::numeric "
            "AND price_delta = trunc(price_delta)",
            name="whole_delta",
        ),
    )
    op.create_index(
        "ix_modifier_group", "modifiers", ["restaurant_id", "modifier_group_id", "sort_order"]
    )
    op.create_table(
        "product_modifier_groups",
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), primary_key=True),
        sa.Column("modifier_group_id", sa.Uuid(), primary_key=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        relation("product_id", "products", True),
        relation("modifier_group_id", "modifier_groups", True),
    )
    op.create_index(
        "ix_link_group", "product_modifier_groups", ["restaurant_id", "modifier_group_id"]
    )


def downgrade() -> None:
    op.drop_table("product_modifier_groups")
    op.drop_table("modifiers")
    op.drop_table("modifier_groups")
    op.drop_table("products")
    op.drop_table("categories")
    op.execute("DROP FUNCTION check_category_tree()")
