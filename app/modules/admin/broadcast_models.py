from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Broadcast(Base):
    __tablename__ = "broadcasts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str] = mapped_column(String(100))
    body: Mapped[str] = mapped_column(String(4096))
    photo: Mapped[str | None] = mapped_column(String(255))
    weekdays: Mapped[list[int]] = mapped_column(JSONB)
    send_time: Mapped[str] = mapped_column(String(5))
    groups: Mapped[list[str]] = mapped_column(JSONB)
    active: Mapped[bool]
    menu_button: Mapped[bool] = mapped_column(server_default=text("false"))
    revision: Mapped[int]


class BroadcastDelivery(Base):
    __tablename__ = "broadcast_deliveries"
    __table_args__ = (
        UniqueConstraint("broadcast_id", "run", "chat_id", name="uq_broadcast_run_chat"),
        Index("ix_broadcast_due", "due", postgresql_where=text("due IS NOT NULL")),
        Index("ix_broadcast_history", "restaurant_id", "created_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    broadcast_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(String(100))
    revision: Mapped[int]
    run: Mapped[str] = mapped_column(String(40))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    recipient: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int]
    state: Mapped[str] = mapped_column(String(16))
    failure: Mapped[str | None] = mapped_column(String(32))
