"""Revoke password sessions on loss of privileges."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION revoke_admin_access() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE admin_sessions SET revoked_at = clock_timestamp(), revoke_reason = 'disabled'
            WHERE user_id = NEW.id AND revoked_at IS NULL;
            RETURN NEW;
        END $$;
    """)
    op.execute("""
        CREATE TRIGGER admin_access_revoked AFTER UPDATE OF role, is_active ON users
        FOR EACH ROW WHEN (
            (OLD.is_active AND NOT NEW.is_active)
            OR (OLD.role = 'ADMIN' AND NEW.role <> 'ADMIN')
        ) EXECUTE FUNCTION revoke_admin_access()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER admin_access_revoked ON users")
    op.execute("DROP FUNCTION revoke_admin_access()")
