import hashlib
import json
from decimal import Decimal

from app.core.errors import AppError
from app.modules.cart.schemas import CartView
from app.modules.orders.models import Fulfillment
from app.modules.orders.schemas import Delivery, DineIn, Preview
from app.modules.restaurants.models import RestaurantSettings
from app.modules.restaurants.schemas import AreaView


def fingerprint(data: Delivery | DineIn) -> str:
    payload = data.model_dump(mode="json")
    if isinstance(data, Delivery):
        # Keep hashes of pre-0014 deliveries stable on replay.
        if data.delivery_area_id is None:
            payload.pop("delivery_area_id", None)
        for field in ("delivery_latitude", "delivery_longitude"):
            value = getattr(data, field)
            digits = value.as_tuple()
            coefficient = "".join(map(str, digits.digits)).rstrip("0")
            payload[field] = (digits.sign, coefficient, value.adjusted()) if value else 0
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def calculate(
    cart: CartView, settings: RestaurantSettings, mode: Fulfillment, area: AreaView | None = None
) -> Preview:
    issues = list(cart.issues)
    fee = Decimal(0)
    if mode == Fulfillment.DELIVERY:
        if settings.delivery_pricing_mode == "AREA":
            if area is None:
                raise AppError(409, "DELIVERY_AREA_REQUIRED", "Выберите район доставки")
            fee = area.fee
        else:
            fee = settings.delivery_fee
        if not settings.delivery_enabled:
            issues.append("DELIVERY_NOT_AVAILABLE")
        if cart.subtotal < settings.minimum_delivery_order_amount:
            issues.append("MINIMUM_ORDER_AMOUNT_NOT_REACHED")
    elif not settings.dine_in_enabled:
        issues.append("DINE_IN_NOT_AVAILABLE")
    return Preview(
        delivery_area_id=area.id if area else None,
        cart_version=cart.version,
        fulfillment_type=mode,
        currency=cart.currency,
        subtotal=cart.subtotal,
        delivery_fee=fee,
        total=cart.subtotal + fee,
        minimum_delivery_order_amount=settings.minimum_delivery_order_amount,
        can_checkout=not issues,
        issues=issues,
    )


def confirm(data: Delivery | DineIn, cart: CartView, quote: Preview) -> None:
    expected = (data.expected_subtotal, data.expected_delivery_fee, data.expected_total)
    if data.cart_version != cart.version:
        code = "CART_CHANGED"
    elif cart.issues:
        code = cart.issues[0]
    elif expected != (quote.subtotal, quote.delivery_fee, quote.total):
        code = "CART_PRICE_CHANGED"
    elif quote.issues:
        code = quote.issues[0]
    else:
        return
    error = AppError(409, code, "Проверьте корзину и условия оформления")
    error.error.details = {
        "preview": quote.model_dump(mode="json"),
        "cart": cart.model_dump(mode="json"),
    }
    raise error
