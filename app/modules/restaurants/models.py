from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, false, func, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.modules.localization.models import Language


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="coordinate_pair"),
        CheckConstraint("currency = 'INR'", name="inr_only"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    default_language_code: Mapped[str] = mapped_column(
        String(35), ForeignKey(Language.code, ondelete="RESTRICT"), server_default="en"
    )
    source_language_code: Mapped[str | None] = mapped_column(
        String(35), ForeignKey(Language.code, ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(255), server_default="Europe/Moscow")
    description: Mapped[str | None] = mapped_column(String(2000))
    address: Mapped[str | None] = mapped_column(String(500))
    phone: Mapped[str | None] = mapped_column(String(16))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric)
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    is_active: Mapped[bool] = mapped_column(server_default=true())
    settings: Mapped["RestaurantSettings"] = relationship(lazy="raise")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RestaurantSettings(Base):
    __tablename__ = "restaurant_settings"
    __table_args__ = (
        CheckConstraint(
            "average_delivery_time_minutes > 0",
            name="positive_delivery_minutes",
        ),
        CheckConstraint(
            "jsonb_typeof(working_hours) = 'array' AND jsonb_array_length(working_hours) = 7",
            name="weekly_hours_length",
        ),
        CheckConstraint("max_cart_units <= 1000", name="cap_restaurant_settings_max_cart_units"),
        CheckConstraint("max_cart_items <= 500", name="cap_restaurant_settings_max_cart_items"),
        CheckConstraint(
            "minimum_delivery_order_amount <= 1000000",
            name="cap_restaurant_settings_minimum_delivery_order_amount",
        ),
        CheckConstraint("delivery_fee <= 100000", name="cap_restaurant_settings_delivery_fee"),
        CheckConstraint("cancellation_timeout_seconds >= 0", name="valid_timeout"),
        CheckConstraint("max_cart_items > 0 AND max_cart_units > 0", name="positive_limits"),
        CheckConstraint(
            "delivery_fee >= 0 AND delivery_fee < 'Infinity'::numeric "
            "AND delivery_fee = trunc(delivery_fee)",
            name="whole_delivery_fee",
        ),
        CheckConstraint(
            "minimum_delivery_order_amount >= 0 "
            "AND minimum_delivery_order_amount < 'Infinity'::numeric "
            "AND minimum_delivery_order_amount = trunc(minimum_delivery_order_amount)",
            name="whole_minimum",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"), unique=True)
    cancellation_timeout_seconds: Mapped[int] = mapped_column(server_default="300")
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric, server_default="200")
    minimum_delivery_order_amount: Mapped[Decimal] = mapped_column(Numeric, server_default="1000")
    max_cart_items: Mapped[int] = mapped_column(server_default="50")
    max_cart_units: Mapped[int] = mapped_column(server_default="100")
    working_hours: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    average_delivery_time_minutes: Mapped[int | None]
    accepting_orders: Mapped[bool] = mapped_column(server_default=false())
    delivery_enabled: Mapped[bool] = mapped_column(server_default=true())
    dine_in_enabled: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
