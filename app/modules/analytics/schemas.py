from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from app.modules.orders.models import Fulfillment, Status

Kind = Literal["today", "yesterday", "last_7_days", "last_30_days", "month_to_date", "custom"]


class QueryParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: Kind = "today"
    date_from: date | None = None
    date_to: date | None = None

    @field_validator("date_from", "date_to", mode="before")
    @classmethod
    def calendar_date(cls, value: object) -> object:
        if isinstance(value, str) and (len(value) != 10 or value[4] != "-" or value[7] != "-"):
            raise ValueError("Expected YYYY-MM-DD")
        return value


class Window(BaseModel):
    kind: Kind
    date_from: date
    date_to: date
    start_at: datetime
    end_exclusive: datetime
    granularity: Literal["hour", "day"]


class Snapshot(BaseModel):
    as_of: datetime
    timezone: str
    currency: Literal["RUB"]


class Amounts(BaseModel):
    completed_amount: str
    items_amount: str
    delivery_amount: str


class Summary(Amounts):
    created_count: int
    completed_count: int
    average_check: str | None


class Point(Amounts):
    start_at: datetime
    end_exclusive: datetime
    created_count: int
    amount_height_bp: int


class Tick(BaseModel):
    amount: str
    height_bp: int


class Share(BaseModel):
    count: int
    percent: str | None


class Leader(BaseModel):
    product_id: UUID
    snapshot_name: str
    current_name: str | None
    is_active: bool | None
    units: int
    amount: str


class Period(Snapshot):
    period: Window
    next_local_midnight: datetime
    summary: Summary
    series: list[Point]
    amount_ticks: list[Tick]
    status_counts: dict[Status, int]
    fulfillment: dict[Fulfillment, Share]
    top_products: list[Leader]


class Recent(BaseModel):
    id: UUID
    order_number: int
    created_at: datetime
    fulfillment_type: Fulfillment
    status: Status
    total: str


class Example(BaseModel):
    id: UUID
    name: str


class Stopped(BaseModel):
    count: int
    items: list[Example]


class Live(Snapshot):
    active_count: int
    recent_orders: list[Recent]
    stop_list: dict[Literal["products", "modifiers"], Stopped]
