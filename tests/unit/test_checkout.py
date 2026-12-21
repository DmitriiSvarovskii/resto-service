from decimal import Decimal

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.modules.orders.pricing import fingerprint
from app.modules.orders.schemas import Delivery, DineIn
from app.modules.orders.service import customer_name
from app.modules.users.models import User

BASE = {
    "customer_phone": "+1 202 555 0123",
    "cart_version": 1,
    "expected_subtotal": "1000",
    "expected_delivery_fee": "200",
    "expected_total": "1200",
}
DELIVERY = {
    **BASE,
    "fulfillment_type": "DELIVERY",
    "delivery_address": "Test",
    "delivery_latitude": 55,
    "delivery_longitude": 37,
}


@pytest.mark.parametrize(
    "change",
    [
        {"customer_phone": "   "},
        {"delivery_address": "  "},
        {"delivery_address": "bad\x00address"},
        {"customer_comment": "bad\x00comment"},
        {"courier_comment": "bad\x00comment"},
        {"delivery_latitude": 91},
        {"delivery_longitude": -181},
        {"delivery_latitude": None},
        {"table_number": None},
        {"cart_version": -1},
        {"expected_total": "1200.01"},
        {"expected_subtotal": 12.5},
        {"expected_delivery_fee": "-1"},
        {"status": "NEW"},
        {"restaurant_id": "wrong"},
        {"user_id": "wrong"},
        {"order_number": 1},
        {"customer_name": "client"},
        {"cancellation_deadline_at": None},
    ],
)
def test_invalid_checkout(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Delivery.model_validate(DELIVERY | change)


@pytest.mark.parametrize("field", ["customer_phone", "delivery_address", "delivery_longitude"])
def test_required_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        Delivery.model_validate({key: value for key, value in DELIVERY.items() if key != field})


def test_normalized_fingerprint() -> None:
    order = Delivery.model_validate(DELIVERY)
    same = Delivery.model_validate(
        DELIVERY | {"customer_phone": "  +1 202 555 0123  ", "delivery_latitude": Decimal("55.00")}
    )
    assert fingerprint(order) == fingerprint(same)
    assert fingerprint(order) != fingerprint(order.model_copy(update={"customer_comment": "new"}))
    with pytest.raises(ValidationError):
        DineIn.model_validate(BASE | {"fulfillment_type": "DINE_IN", "courier_comment": "x"})


async def test_order_auth(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/orders", json=DELIVERY, headers={"Idempotency-Key": "example"}
    )
    assert response.status_code == 401
    assert (await client.post("/api/v1/orders/preview", json={})).status_code == 401


def test_customer_name() -> None:
    user = User(first_name="Test")
    assert customer_name(user) == "Test"
    user.last_name = " Example "
    assert customer_name(user) == "Test Example"
