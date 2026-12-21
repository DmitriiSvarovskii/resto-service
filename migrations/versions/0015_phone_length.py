"""Keep free-form phone numbers up to the API limit without truncation."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_COLUMNS = (("users", "phone"), ("restaurants", "phone"), ("orders", "customer_phone"))


def upgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(table, column, existing_type=sa.String(16), type_=sa.String(40))


def downgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(table, column, existing_type=sa.String(40), type_=sa.String(16))
