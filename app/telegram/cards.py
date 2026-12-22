from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton as Button
from aiogram.types import InlineKeyboardMarkup

from app.modules.orders.models import Fulfillment, Order, Status, TelegramDelivery
from app.modules.orders.transitions import allowed_transitions
from app.modules.restaurants.models import Restaurant

# Stable short codes keep callbacks below Telegram's 64-byte limit.
CODES = dict(
    zip(
        "NCPRDFAJ",
        (
            Status.NEW,
            Status.CONFIRMED,
            Status.PREPARING,
            Status.READY,
            Status.OUT_FOR_DELIVERY,
            Status.COMPLETED,
            Status.CANCELLED,
            Status.REJECTED,
        ),
        strict=True,
    )
)
CODE = {status: key for key, status in CODES.items()}
LABELS = {
    Status.NEW: ("Ожидает подтверждения", "Awaiting confirmation"),
    Status.CONFIRMED: ("Принят", "Confirmed"),
    Status.PREPARING: ("Готовится", "Preparing"),
    Status.READY: ("Готов", "Ready"),
    Status.OUT_FOR_DELIVERY: ("В доставке", "Out for delivery"),
    Status.COMPLETED: ("Выполнен", "Completed"),
    Status.CANCELLED: ("Отменён", "Cancelled"),
    Status.REJECTED: ("Отклонён", "Rejected"),
}
ACTIONS = {
    Status.CONFIRMED: ("Принять заказ", "Accept order"),
    Status.PREPARING: ("Начать приготовление", "Start preparing"),
    Status.READY: ("Заказ готов", "Mark ready"),
    Status.OUT_FOR_DELIVERY: ("Передать в доставку", "Send for delivery"),
    Status.COMPLETED: ("Завершить заказ", "Complete order"),
    Status.CANCELLED: ("Отменить заказ", "Cancel order"),
}


def clean(value: str) -> str:
    return " ".join(value.split())


def card(
    restaurant: Restaurant, order: Order, job: TelegramDelivery, menu_url: str | None = None
) -> tuple[str, InlineKeyboardMarkup]:
    lang = 0 if restaurant.default_language_code == "ru" else 1
    status = Status(order.status)
    mode = Fulfillment(order.fulfillment_type)
    date = order.created_at.astimezone(ZoneInfo(restaurant.timezone))
    title = f"{('Заказ', 'Order')[lang]} №{order.order_number} · {date:%d.%m.%Y %H:%M}"
    title += f"\n{LABELS[status][lang]} · "
    title += (
        ("Доставка", "Delivery") if mode == Fulfillment.DELIVERY else ("В заведении", "Dine in")
    )[lang]
    lines = [f"{clean(order.customer_name)} · {clean(order.customer_phone)}"]
    for value, ru, en in (
        (order.table_number, "Стол", "Table"),
        (order.delivery_area_name, "Район", "Area"),
        (order.delivery_address, "Адрес", "Address"),
        (order.courier_comment, "Курьеру", "Courier"),
        (order.customer_comment, "Комментарий", "Comment"),
        (order.cancellation_reason or order.rejection_reason, "Причина", "Reason"),
    ):
        if value:
            lines.append(f"{(ru, en)[lang]}: {clean(value)}")
    lines.append("")
    for item in order.items:
        lines.append(f"• {item.quantity} × {clean(item.product_name)} · {item.item_total:.0f} ₹")
        lines.extend(
            f"  + {clean(m.modifier_group_name)}: {clean(m.modifier_name)}" for m in item.modifiers
        )
    total = (
        f"{('Блюда', 'Food')[lang]} {order.subtotal:.0f} ₹ · "
        f"{('Доставка', 'Delivery')[lang]} {order.delivery_fee:.0f} ₹\n"
        f"{('Итого', 'Total')[lang]} {order.total:.0f} ₹"
    )
    pages = [""]
    for line in lines:
        if len(pages[-1]) + len(line) > 1800:
            pages.append("")
        pages[-1] += line + "\n"
    page = min(job.page, len(pages) - 1)
    prefix = f"o:{job.id.hex}:{CODE[status]}:"
    rows: list[list[Button]] = []
    if order.delivery_latitude is not None and order.delivery_longitude is not None:
        point = f"{order.delivery_latitude:f},{order.delivery_longitude:f}"
        rows.append(
            [
                Button(
                    text=("Точка доставки", "Delivery location")[lang],
                    url=f"https://www.google.com/maps/search/?api=1&query={point}",
                )
            ]
        )
    if len(pages) > 1:
        rows.append(
            [
                Button(text=f"{arrow} {i + 1}/{len(pages)}", callback_data=prefix + str(i))
                for i, arrow in ((page - 1, "‹"), (page + 1, "›"))
                if 0 <= i < len(pages)
            ]
        )
    label = ("Открыть заказ", "Open order")
    if menu_url:
        rows.append(
            [
                Button(
                    text=label[lang],
                    url=f"{menu_url}=staff_{order.id.hex}",
                )
            ]
        )
        label = ("Управлять в чате", "Manage in chat")
    if job.opened:
        label = ("Обновить", "Refresh")
        for target in allowed_transitions(status, mode):
            rows.append([Button(text=ACTIONS[target][lang], callback_data=prefix + CODE[target])])
    rows.append([Button(text=label[lang], callback_data=prefix + "open")])
    return f"{title}\n\n{pages[page]}\n{total}", InlineKeyboardMarkup(inline_keyboard=rows)
