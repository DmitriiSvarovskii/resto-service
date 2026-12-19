from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import AppError
from app.modules.orders.models import Fulfillment, Status
from app.modules.orders.transitions import cancellation_error, validate

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize("mode", list(Fulfillment))
def test_all_admin_transitions(mode: Fulfillment) -> None:
    path = [Status.NEW, Status.CONFIRMED, Status.PREPARING, Status.READY]
    if mode == Fulfillment.DELIVERY:
        path.append(Status.OUT_FOR_DELIVERY)
    path.append(Status.COMPLETED)
    allowed = set(zip(path[:-1], path[1:], strict=True))
    allowed.update({(Status.NEW, Status.REJECTED), (Status.CONFIRMED, Status.REJECTED)})
    for current in Status:
        for target in Status:
            if (current, target) in allowed:
                validate(current, target, mode, NOW, NOW, admin=True, comment="Reason")
            else:
                with pytest.raises(AppError) as error:
                    validate(current, target, mode, NOW, NOW, admin=True, comment="Reason")
                assert error.value.error.code == "INVALID_ORDER_STATUS_TRANSITION"


@pytest.mark.parametrize("status", list(Status))
def test_cancellation_window(status: Status) -> None:
    for delta in [-1, 0, 1]:
        clock = NOW + timedelta(microseconds=delta)
        code = cancellation_error(status, NOW, clock)
        if status not in (Status.NEW, Status.CONFIRMED):
            assert code == "ORDER_CANCELLATION_NOT_ALLOWED"
        elif delta < 0:
            assert code is None
        else:
            assert code == "ORDER_CANCELLATION_EXPIRED"


def test_rejection_and_permissions() -> None:
    for reason in [None, "", "   "]:
        with pytest.raises(AppError) as error:
            validate(
                Status.NEW,
                Status.REJECTED,
                Fulfillment.DINE_IN,
                NOW,
                NOW,
                admin=True,
                comment=reason,
            )
        assert error.value.status == 422
    with pytest.raises(AppError) as denied:
        validate(
            Status.NEW, Status.CONFIRMED, Fulfillment.DELIVERY, NOW, NOW, admin=False, comment=None
        )
    assert denied.value.status == 403
