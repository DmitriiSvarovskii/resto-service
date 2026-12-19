from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.modules.cart.models import CartItem
from app.modules.cart.schemas import AddItem, ChangeItem
from app.modules.cart.service import item_view, selection_key
from app.modules.catalog.models import Modifier, Product


@pytest.mark.parametrize("quantity", [0, -1, 1.5, True, "2", None])
def test_quantity(quantity: object) -> None:
    with pytest.raises(ValidationError):
        AddItem.model_validate({"product_id": uuid4(), "quantity": quantity})
    with pytest.raises(ValidationError):
        ChangeItem.model_validate({"quantity": quantity})


def test_contract() -> None:
    for body in [{}, {"quantity": 1, "modifier_ids": None}, {"price": 0}, {"user_id": uuid4()}]:
        with pytest.raises(ValidationError):
            ChangeItem.model_validate(body)
    assert ChangeItem(modifier_ids=[]).modifier_ids == []
    assert ChangeItem(quantity=1).modifier_ids is None
    a, b = uuid4(), uuid4()
    assert selection_key([a, b]) == selection_key([b, a]) != selection_key([a])


def test_hidden_product_prices() -> None:
    product = Product(id=uuid4(), name="Test", price=Decimal(500), is_active=False)
    row = CartItem(id=uuid4(), quantity=3, unit_price_at_selection=Decimal(510))
    extra = Modifier(
        id=uuid4(), name="Extra", price_delta=Decimal(50), is_active=True, is_available=True
    )
    result = item_view(row, product, [extra], None)
    assert result.issues == ["PRODUCT_INACTIVE"]
    assert result.previous_unit_total == 510
    assert result.unit_total == 550
    assert result.item_total == 1650


async def test_auth_required(client: AsyncClient) -> None:
    cart = "/api/v1/cart"
    path = f"{cart}/items/{uuid4()}"
    assert (await client.get(cart)).status_code == 401
    assert (await client.post(f"{cart}/items", json={})).status_code == 401
    assert (await client.patch(path, json={})).status_code == 401
    assert (await client.delete(path)).status_code == 401
    assert (await client.delete(cart)).status_code == 401
