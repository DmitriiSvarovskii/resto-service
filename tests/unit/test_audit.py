import logging
from collections.abc import AsyncIterator
from decimal import Decimal
from io import StringIO
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import TypeAdapter, ValidationError
from starlette.applications import Starlette

from app.core.body import BodyLimit
from app.core.logging import ApplicationLog, configure_logging
from app.modules.admin.schemas import Assignments, ProductPatch, SettingsPatch
from app.modules.cart.models import CartItem
from app.modules.cart.schemas import AddItem, ChangeItem
from app.modules.cart.service import item_view
from app.modules.catalog.models import Modifier, Product
from app.modules.orders.schemas import Cancellation
from app.modules.restaurants.schemas import Extras, Fee, GrandTotal, Rubles, Subtotal, UnitAmount
from app.modules.users.schemas import TelegramUser


def test_private_diagnostics(caplog: pytest.LogCaptureFixture) -> None:
    configure_logging("INFO")
    private = "Authorization Bearer fake.jwt.token initData postgres://secret +12025550123 Street"
    sources = ("uvicorn.error", "asyncio", "sqlalchemy.pool", "asyncpg", "uvicorn.access")
    for name in (*sources, "app.core.errors", "asyncpg.pool", "asyncpg.protocol.connection"):
        try:
            raise RuntimeError(private)
        except RuntimeError:
            logging.getLogger(name).exception("Request %s", private)
    assert "Server diagnostic" in caplog.text
    for name in ("asyncpg", "asyncpg.pool", "asyncpg.protocol.connection"):
        assert (name, logging.ERROR, "PostgreSQL driver error") in caplog.record_tuples
    for value in private.split():
        assert value not in caplog.text


@pytest.mark.parametrize("propagate", [False, True])
def test_driver_handler(propagate: bool, caplog: pytest.LogCaptureFixture) -> None:
    configure_logging("INFO")
    factory = logging.getLogRecordFactory()
    configure_logging("INFO")
    assert logging.getLogRecordFactory() is factory
    logger = logging.getLogger("asyncpg.pool.audit")
    original = logger.propagate
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = propagate
    try:
        raise RuntimeError("private traceback")
    except RuntimeError:
        logger.exception("private message %s", "private argument", stack_info=True)
    finally:
        logger.propagate = original
        logger.removeHandler(handler)
        handler.close()
    assert output.getvalue().strip() == "asyncpg.pool.audit ERROR PostgreSQL driver error"
    assert ("asyncpg.pool.audit" in caplog.text) is propagate
    assert "private" not in caplog.text


def test_driver_cached_diagnostics() -> None:
    record = logging.LogRecord("asyncpg", logging.ERROR, "driver.py", 1, "%s", ("secret",), None)
    record.message = "cached secret"
    record.exc_text = "cached traceback"
    record.stack_info = "sensitive stack"
    assert ApplicationLog().filter(record)
    assert record.message == record.getMessage() == "PostgreSQL driver error"
    assert record.args == ()
    assert record.exc_info is record.exc_text is record.stack_info is None
    other = logging.LogRecord("asyncpg_extra", logging.INFO, "other.py", 1, "unchanged", (), None)
    assert ApplicationLog().filter(other)
    assert other.getMessage() == "unchanged"


def test_reject_invalid_text() -> None:
    for value in ("bad\x00text", "\ud800"):
        with pytest.raises(ValidationError):
            Cancellation(reason=value)
        with pytest.raises(ValidationError):
            TelegramUser.model_validate({"id": 1, "first_name": value})


async def test_contract(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()
    order = spec["paths"]["/api/v1/orders"]["post"]
    assert order["security"]
    assert any(p["name"] == "Idempotency-Key" and p["required"] for p in order["parameters"])
    responses = order["responses"]
    for status in ("200", "201", "401", "403", "409", "413", "422", "503"):
        assert status in responses
    for status, name in (("409", "CheckoutConflict"), ("422", "ErrorResponse")):
        schema = responses[status]["content"]["application/json"]["schema"]
        assert schema["$ref"].endswith("/" + name)
    schemas = spec["components"]["schemas"]
    product = schemas["ProductPatch"]["properties"]
    assert product["name"]["type"] == "string"
    assert {"type": "null"} in product["description"]["anyOf"]
    assert schemas["ChangeItem"]["minProperties"] == 1
    assert schemas["AddItem"]["properties"]["modifier_ids"]["maxItems"] == 256
    assert schemas["OrderView"]["properties"]["total"]["type"] == "string"
    assert spec["components"]["securitySchemes"]["HTTPBearer"]["bearerFormat"] == "JWT"
    params = spec["paths"]["/api/v1/products"]["get"]["parameters"]
    size = next(p["schema"] for p in params if p["name"] == "page_size")
    assert size["default"] == 20 and size["maximum"] == 100


@pytest.mark.parametrize("size", [32, 33])
@pytest.mark.parametrize("stream", [True, False])
async def test_byte_limit(size: int, stream: bool) -> None:
    async def chunks() -> AsyncIterator[bytes]:
        yield b"a" * 16
        yield b"b" * (size - 16)

    transport = ASGITransport(app=BodyLimit(Starlette(), limit=32))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/", content=chunks() if stream else b"a" * size)
    if size == 32:
        assert response.status_code == 404
    else:
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"


@pytest.mark.parametrize(
    ("kind", "limit"),
    [
        (Rubles, 1_000_000),
        (Fee, 100_000),
        (Extras, 256_000_000),
        (UnitAmount, 257_000_000),
        (Subtotal, 257_000_000_000),
        (GrandTotal, 257_000_100_000),
    ],
)
def test_exact_limits(kind: object, limit: int) -> None:
    adapter = TypeAdapter(kind)
    value = adapter.validate_python(str(limit))
    assert value == Decimal(limit)
    assert adapter.dump_python(value, mode="json") == str(limit)
    for invalid in (limit + 1, "1e1000000", "1e-500", "0.0000000000000000000000000001"):
        with pytest.raises(ValidationError):
            adapter.validate_python(invalid)


def test_largest_line() -> None:
    product = Product(id=uuid4(), name="Test", price=Decimal(1_000_000), is_active=False)
    options = [
        Modifier(
            id=uuid4(),
            name="Extra",
            price_delta=Decimal(1_000_000),
            is_active=True,
            is_available=True,
        )
        for _ in range(256)
    ]
    row = CartItem(id=uuid4(), quantity=1000, unit_price_at_selection=Decimal(257_000_000))
    line = item_view(row, product, options, None)
    assert line.modifiers_total == 256_000_000
    assert line.unit_total == 257_000_000
    assert line.item_total == 257_000_000_000


def test_settings_and_arrays() -> None:
    values = {
        "max_cart_items": 500,
        "max_cart_units": 1000,
        "minimum_delivery_order_amount": 1_000_000,
        "delivery_fee": 100_000,
    }
    SettingsPatch.model_validate(values)
    for key, value in values.items():
        with pytest.raises(ValidationError):
            SettingsPatch.model_validate({key: value + 1})
    with pytest.raises(ValidationError):
        ProductPatch.model_validate({"price": "1000001"})
    ids = [uuid4() for _ in range(256)]
    AddItem(product_id=uuid4(), quantity=1000, modifier_ids=ids)
    Assignments(modifier_group_ids=ids)
    ids.append(uuid4())
    with pytest.raises(ValidationError):
        AddItem(product_id=uuid4(), modifier_ids=ids)
    with pytest.raises(ValidationError):
        ChangeItem(modifier_ids=ids)
    with pytest.raises(ValidationError):
        Assignments(modifier_group_ids=ids)


async def test_real_body_limit(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/telegram", content=b"a" * 131073)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
