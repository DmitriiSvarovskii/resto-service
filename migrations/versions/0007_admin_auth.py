"""Allow standalone administrators and add password sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "telegram_id", existing_type=sa.BigInteger(), nullable=True)
    op.create_check_constraint(
        "telegram_or_admin", "users", "telegram_id IS NOT NULL OR role = 'ADMIN'"
    )
    timestamp = sa.DateTime(timezone=True)
    op.create_table(
        "admin_credentials",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("login", sa.String(64), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("password_version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", timestamp, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", timestamp, nullable=False, server_default=sa.func.now()),
        sa.Column("password_changed_at", timestamp, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "login COLLATE \"C\" ~ '^[a-z0-9._-]{3,64}$'",
            name="admin_login_format",
        ),
        sa.CheckConstraint("password_version > 0", name="admin_version_positive"),
    )
    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("admin_credentials.user_id"), nullable=False),
        sa.Column("password_version", sa.BigInteger(), nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
        sa.Column("expires_at", timestamp, nullable=False),
        sa.Column("last_refreshed_at", timestamp),
        sa.Column("revoked_at", timestamp),
        sa.Column("revoke_reason", sa.String(16)),
        sa.CheckConstraint("expires_at > created_at", name="admin_session_duration"),
        sa.CheckConstraint(
            "revoke_reason IN ('logout','reuse','password','disabled','operator','replaced')",
            name="admin_revocation_reason",
        ),
    )
    op.create_index(
        "ix_admin_open",
        "admin_sessions",
        ["user_id"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index("ix_admin_expiry", "admin_sessions", ["expires_at"])
    op.create_table(
        "admin_refresh_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("admin_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("digest", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("issued_at", timestamp, nullable=False),
        sa.Column("consumed_at", timestamp),
        sa.CheckConstraint("octet_length(digest) = 32", name="admin_digest_size"),
    )
    op.create_index("ix_refresh_session", "admin_refresh_tokens", ["session_id"])
    op.create_index(
        "uq_refresh_current",
        "admin_refresh_tokens",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL"),
    )
    op.create_table(
        "admin_auth_limits",
        sa.Column("scope", sa.String(16), primary_key=True),
        sa.Column("bucket_digest", sa.LargeBinary(), primary_key=True),
        sa.Column("window_start", timestamp, nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("blocked_until", timestamp),
        sa.CheckConstraint("attempts >= 0", name="admin_attempts_nonnegative"),
    )
    op.create_index("ix_auth_window", "admin_auth_limits", ["window_start"])


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM users WHERE telegram_id IS NULL)
                OR EXISTS (SELECT FROM admin_credentials) THEN
                RAISE EXCEPTION 'Manual account migration required';
            END IF;
        END $$;
    """)
    op.drop_table("admin_auth_limits")
    op.drop_table("admin_refresh_tokens")
    op.drop_table("admin_sessions")
    op.drop_table("admin_credentials")
    op.drop_constraint("telegram_or_admin", "users", type_="check")
    op.alter_column("users", "telegram_id", existing_type=sa.BigInteger(), nullable=False)
