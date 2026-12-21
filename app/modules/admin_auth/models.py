from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.modules.localization.models import Language


class Credential(Base):
    __tablename__ = "admin_credentials"
    __table_args__ = (
        CheckConstraint(
            "login COLLATE \"C\" ~ '^[a-z0-9._-]{3,64}$'",
            name="admin_login_format",
        ),
        CheckConstraint("password_version > 0", name="admin_version_positive"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    admin_language_code: Mapped[str | None] = mapped_column(
        String(35), ForeignKey(Language.code, ondelete="RESTRICT")
    )
    login: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    password_version: Mapped[int] = mapped_column(BigInteger, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="admin_session_duration"),
        CheckConstraint(
            "revoke_reason IN ('logout','reuse','password','disabled','operator','replaced')",
            name="admin_revocation_reason",
        ),
        Index("ix_admin_open", "user_id", postgresql_where=text("revoked_at IS NULL")),
        Index("ix_admin_expiry", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("admin_credentials.user_id"))
    password_version: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(String(16))


class RefreshToken(Base):
    __tablename__ = "admin_refresh_tokens"
    __table_args__ = (
        CheckConstraint("octet_length(digest) = 32", name="admin_digest_size"),
        Index("ix_refresh_session", "session_id"),
        Index(
            "uq_refresh_current",
            "session_id",
            unique=True,
            postgresql_where=text("consumed_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("admin_sessions.id", ondelete="CASCADE"))
    digest: Mapped[bytes] = mapped_column(unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthLimit(Base):
    __tablename__ = "admin_auth_limits"
    __table_args__ = (
        CheckConstraint("attempts >= 0", name="admin_attempts_nonnegative"),
        Index("ix_auth_window", "window_start"),
    )

    scope: Mapped[str] = mapped_column(String(16), primary_key=True)
    bucket_digest: Mapped[bytes] = mapped_column(primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int]
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
