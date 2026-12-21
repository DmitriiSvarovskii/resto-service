"""Add restaurant localization and copy the explicitly selected Russian catalog."""

from uuid import UUID

import sqlalchemy as sa
from alembic import context, op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

_LANGUAGE_FIELDS = (
    ("users", "client_language_code"),
    ("admin_credentials", "admin_language_code"),
    ("restaurants", "default_language_code"),
    ("restaurants", "source_language_code"),
    ("orders", "checkout_language_code"),
)
_OWNERS = (
    ("restaurants", "restaurant"),
    ("categories", "category"),
    ("products", "product"),
    ("modifier_groups", "modifier_group"),
    ("modifiers", "modifier"),
)


def _create_translations(owner: str, kind: str) -> None:
    table = f"{kind}_translations"
    key = f"{kind}_id"
    columns = [sa.Column("restaurant_id", sa.Uuid(), primary_key=True)]
    constraints: list[sa.Constraint] = [
        sa.ForeignKeyConstraint(
            ["restaurant_id", "language_code"],
            ["restaurant_languages.restaurant_id", "restaurant_languages.language_code"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("name ~ '[^[:space:]]'", name=f"ck_{table}_name"),
    ]
    if owner != "restaurants":
        columns.append(sa.Column(key, sa.Uuid(), primary_key=True))
        constraints.append(
            sa.ForeignKeyConstraint(
                ["restaurant_id", key],
                [f"{owner}.restaurant_id", f"{owner}.id"],
                ondelete="CASCADE",
            )
        )
    columns.append(sa.Column("language_code", sa.String(35), primary_key=True))
    columns.append(sa.Column("name", sa.String(200), nullable=kind != "modifier"))
    if kind != "modifier":
        columns.append(sa.Column("description", sa.String(2000), nullable=True))
        constraints.append(
            sa.CheckConstraint(
                "name IS NOT NULL OR description IS NOT NULL", name=f"ck_{table}_content"
            )
        )
    op.create_table(table, *columns, *constraints)
    if owner != "restaurants":
        op.create_index(f"ix_{table}_batch", table, ["restaurant_id", "language_code", key])


def _copy_russian(owner: str, kind: str, restaurant_id: UUID) -> None:
    # All identifiers come from _OWNERS. Only the UUID is supplied by the operator.
    scope = "id" if owner == "restaurants" else "restaurant_id"
    fields = ["restaurant_id"]
    values = [scope]
    if owner != "restaurants":
        fields.append(f"{kind}_id")
        values.append("id")
    fields.extend(["language_code", "name"])
    values.extend(["'ru'", "name"])
    if kind != "modifier":
        fields.append("description")
        values.append("description")
    target = f"{kind}_translations"
    names = ", ".join(fields)
    source = f"SELECT {', '.join(values)} FROM {owner} WHERE {scope} = :rid"
    params = {"rid": restaurant_id}
    conn = op.get_bind()
    conn.execute(sa.text(f"INSERT INTO {target} ({names}) {source}"), params)
    # EXCEPT compares NULL and empty descriptions distinctly.
    missing = conn.scalar(
        sa.text(f"SELECT EXISTS ({source} EXCEPT SELECT {names} FROM {target})"), params
    )
    if missing:
        raise RuntimeError(f"Translation verification failed for {owner}")


def upgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Revision 0010 requires an online connection for data verification")
    conn = op.get_bind()
    op.execute("LOCK TABLE restaurants IN SHARE ROW EXCLUSIVE MODE")
    selected = context.get_x_argument(as_dictionary=True).get("marcello_id")
    restaurant_id = None
    if selected and selected != "none":
        restaurant_id = UUID(selected)
        if not conn.scalar(
            sa.text("SELECT EXISTS (SELECT 1 FROM restaurants WHERE id = :rid)"),
            {"rid": restaurant_id},
        ):
            raise RuntimeError("Unknown Marcello restaurant UUID")
    elif selected != "none" and conn.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM restaurants)")):
        raise RuntimeError("Specify -x marcello_id=UUID or -x marcello_id=none if absent")

    op.create_table(
        "languages",
        sa.Column("code", sa.String(35), primary_key=True),
        sa.Column("native_name", sa.String(100), nullable=False),
        sa.CheckConstraint("code ~ '^[a-z]{2,8}(-[a-z0-9]{1,8})*$'", name="ck_language_code"),
        sa.CheckConstraint("native_name ~ '[^[:space:]]'", name="ck_language_native_name"),
    )
    op.execute("INSERT INTO languages VALUES ('ru', 'Русский'), ('en', 'English')")
    op.create_table(
        "restaurant_languages",
        sa.Column(
            "restaurant_id",
            sa.Uuid(),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "language_code",
            sa.String(35),
            sa.ForeignKey("languages.code", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint("language_code <> 'en' OR is_enabled", name="ck_restaurant_en_enabled"),
    )
    op.create_index("ix_restaurant_languages_code", "restaurant_languages", ["language_code"])
    for owner, kind in _OWNERS:
        _create_translations(owner, kind)

    for table, field in _LANGUAGE_FIELDS:
        op.add_column(table, sa.Column(field, sa.String(35), nullable=True))
        op.create_foreign_key(
            f"fk_{table}_{field}", table, "languages", [field], ["code"], ondelete="RESTRICT"
        )

    op.execute(
        "INSERT INTO restaurant_languages (restaurant_id, language_code) "
        "SELECT id, 'en' FROM restaurants"
    )
    if restaurant_id is not None:
        params = {"rid": restaurant_id}
        conn.execute(
            sa.text(
                "UPDATE restaurants SET source_language_code = 'ru', default_language_code = 'ru' "
                "WHERE id = :rid"
            ),
            params,
        )
        conn.execute(
            sa.text(
                "INSERT INTO restaurant_languages (restaurant_id, language_code) "
                "VALUES (:rid, 'ru')"
            ),
            params,
        )
        op.execute(
            "LOCK TABLE categories, products, modifier_groups, modifiers "
            "IN SHARE ROW EXCLUSIVE MODE"
        )
        for owner, kind in _OWNERS:
            _copy_russian(owner, kind, restaurant_id)

    op.execute(
        "UPDATE restaurants SET default_language_code = 'en' WHERE default_language_code IS NULL"
    )
    if conn.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM restaurants r WHERE NOT EXISTS "
            "(SELECT 1 FROM restaurant_languages l WHERE l.restaurant_id = r.id "
            "AND l.language_code = r.default_language_code AND l.is_enabled))"
        )
    ):
        raise RuntimeError("Missing enabled restaurant default language")
    op.alter_column("restaurants", "default_language_code", nullable=False, server_default="en")


def downgrade() -> None:
    # Destructive for localization data, including preferences and checkout languages.
    for table, field in reversed(_LANGUAGE_FIELDS):
        op.drop_constraint(f"fk_{table}_{field}", table, type_="foreignkey")
        op.drop_column(table, field)
    for _, kind in reversed(_OWNERS):
        op.drop_table(f"{kind}_translations")
    op.drop_table("restaurant_languages")
    op.drop_table("languages")
