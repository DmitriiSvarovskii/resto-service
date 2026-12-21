from datetime import UTC, datetime

from app.core.errors import AppError
from app.modules.orders.models import Fulfillment, Status

CANCELLABLE = frozenset({Status.NEW, Status.CONFIRMED})
COMMON = {
    Status.NEW: Status.CONFIRMED,
    Status.CONFIRMED: Status.PREPARING,
    Status.PREPARING: Status.READY,
}
NEXT = {
    Fulfillment.DELIVERY: {
        **COMMON,
        Status.READY: Status.OUT_FOR_DELIVERY,
        Status.OUT_FOR_DELIVERY: Status.COMPLETED,
    },
    Fulfillment.DINE_IN: {**COMMON, Status.READY: Status.COMPLETED},
}


def now_utc() -> datetime:
    return datetime.now(UTC)


def cancellation_error(status: Status, deadline: datetime, now: datetime) -> str | None:
    if status not in CANCELLABLE:
        return "ORDER_CANCELLATION_NOT_ALLOWED"
    if now >= deadline:
        return "ORDER_CANCELLATION_EXPIRED"
    return None


def allowed_transitions(status: Status, mode: Fulfillment) -> list[Status]:
    next_status = NEXT[mode].get(status)
    result = [next_status] if next_status is not None else []
    if status in CANCELLABLE:
        result.append(Status.REJECTED)
    if status not in {Status.COMPLETED, Status.CANCELLED, Status.REJECTED}:
        result.append(Status.CANCELLED)
    return result


def validate(
    status: Status,
    target: Status,
    mode: Fulfillment,
    deadline: datetime,
    now: datetime,
    *,
    admin: bool,
    comment: str | None,
) -> None:
    if not admin:
        if target != Status.CANCELLED:
            raise AppError(403, "ADMIN_REQUIRED", "Недостаточно прав")
        code = cancellation_error(status, deadline, now)
        if code == "ORDER_CANCELLATION_EXPIRED":
            raise AppError(409, code, "Срок отмены заказа истёк")
        if code:
            raise AppError(409, code, "Статус заказа не допускает отмену")
    elif target not in allowed_transitions(status, mode):
        raise AppError(409, "INVALID_ORDER_STATUS_TRANSITION", "Недопустимый переход статуса")
    elif target == Status.CANCELLED and (not comment or not comment.strip()):
        raise AppError(422, "CANCELLATION_REASON_REQUIRED", "Укажите причину отмены")
    elif target == Status.REJECTED and (not comment or not comment.strip()):
        raise AppError(422, "REJECTION_REASON_REQUIRED", "Укажите причину отклонения")
