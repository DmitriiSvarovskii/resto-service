from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.admin import schemas as dto
from app.modules.orders.models import Fulfillment, Status
from app.modules.orders.transitions import allowed_transitions


@pytest.mark.parametrize(
    ("model", "fields"),
    [
        (dto.RestaurantPatch, {"is_active": False}),
        (dto.RestaurantPatch, {"currency": "USD"}),
        (dto.RestaurantPatch, {"latitude": -91}),
        (dto.RestaurantPatch, {"phone": "1" * 41}),
        (dto.SettingsPatch, {"max_cart_units": 0}),
        (dto.SettingsPatch, {"accepting_orders": "true"}),
        (dto.SettingsPatch, {"delivery_fee": "0.001"}),
        (dto.SettingsPatch, {"minimum_delivery_order_amount": -1}),
        (dto.SettingsPatch, {"cancellation_timeout_seconds": -1}),
        (dto.CategoryPatch, {"restaurant_id": uuid4()}),
        (dto.CategoryPatch, {"name": "  "}),
        (dto.CategoryPatch, {"image_url": "file:///test"}),
        (dto.ProductPatch, {"price": "120.50"}),
        (dto.ProductPatch, {"weight": 0}),
        (dto.ProductPatch, {"price": None}),
        (dto.ProductPatch, {}),
        (dto.GroupPatch, {"min_selections": -1}),
        (dto.ModifierPatch, {"modifier_group_id": uuid4()}),
        (dto.ModifierPatch, {"price_delta": -10}),
        (dto.ModifierPatch, {"price_delta": 12.5}),
        (dto.ProductQuery, {"page_size": 101}),
        (dto.OrderQuery, {"date_from": "2026-01-01T00:00:00"}),
        (dto.OrderQuery, {"date_from": "2026-02-01T12:00Z", "date_to": "2026-02-01T12:30+02:00"}),
        (dto.StatusChange, {"status": "READY", "actor_user_id": uuid4()}),
    ],
)
def test_invalid_fields(model: type[dto.Input], fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(fields)


def test_partial_updates() -> None:
    patch = dto.SettingsPatch.model_validate({"delivery_fee": "250"})
    assert patch.model_dump(exclude_unset=True) == {"delivery_fee": Decimal(250)}
    assert dto.CategoryPatch(parent_id=None).model_fields_set == {"parent_id"}
    assert dto.ModifierPatch(price_delta=Decimal(0)).price_delta == 0
    assert dto.RestaurantPatch(phone="+1 202 555 0123").phone == "+1 202 555 0123"
    uid = uuid4()
    with pytest.raises(ValidationError):
        dto.Assignments(modifier_group_ids=[uid, uid])


@pytest.mark.parametrize("mode", list(Fulfillment))
def test_no_admin_cancel(mode: Fulfillment) -> None:
    for status in Status:
        assert Status.CANCELLED not in allowed_transitions(status, mode)
    for terminal in (Status.REJECTED, Status.CANCELLED, Status.COMPLETED):
        assert allowed_transitions(terminal, mode) == []
