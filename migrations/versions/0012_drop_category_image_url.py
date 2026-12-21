"""Remove the unused category image URL."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("categories", "image_url")


def downgrade() -> None:
    op.add_column("categories", sa.Column("image_url", sa.String(2048), nullable=True))
