from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.modules.catalog.schemas import GroupView, ModifierView, ProductPage, ProductView
from app.modules.catalog.service import unit_price


def option(amount: int) -> ModifierView:
    return ModifierView(id=uuid4(), name="Option", price_delta=Decimal(amount), is_available=True)


def group(minimum: int, maximum: int) -> GroupView:
    return GroupView(
        id=uuid4(),
        name="Group",
        description=None,
        min_selections=minimum,
        max_selections=maximum,
        modifiers=[option(0), option(50), option(100)],
    )


@pytest.fixture
def item() -> ProductView:
    return ProductView(
        id=uuid4(),
        name="Pizza",
        category_id=uuid4(),
        weight=None,
        description=None,
        image_url=None,
        price=Decimal(500),
        is_available=True,
        modifier_groups=[group(1, 1), group(0, 2)],
    )


def test_selection(item: ProductView) -> None:
    size, extras = item.modifier_groups
    small, large, _ = [m.id for m in size.modifiers]
    a, b, c = [m.id for m in extras.modifiers]
    assert unit_price(item, [small]) == 500
    assert unit_price(item, [b, large, c]) == 700
    for ids in [[], [b], [small, large], [small, a, b, c], [small, b, b], [small, uuid4()]]:
        with pytest.raises(AppError) as error:
            unit_price(item, ids)
        assert error.value.error.code == "INVALID_MODIFIERS"
    extras.modifiers[1].is_available = False
    with pytest.raises(AppError):
        unit_price(item, [small, b])
    item.is_available = False
    with pytest.raises(AppError) as unavailable:
        unit_price(item, [small])
    assert unavailable.value.error.code == "PRODUCT_NOT_AVAILABLE"


def test_whole_rubles(item: ProductView) -> None:
    for value in ["-1", "1.01", "0.00000001"]:
        with pytest.raises(ValidationError):
            ProductView.model_validate({**item.model_dump(), "price": value})
        with pytest.raises(ValidationError):
            ModifierView.model_validate({**option(0).model_dump(), "price_delta": value})


@pytest.mark.parametrize(("total", "expected"), [(0, 0), (1, 1), (20, 1), (21, 2), (40, 2)])
def test_total_pages(total: int, expected: int) -> None:
    page = ProductPage(items=[], total=total, page=3, page_size=20)
    assert page.model_dump()["total_pages"] == expected
