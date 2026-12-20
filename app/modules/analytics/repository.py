"""One statement snapshot per response, including all independent aggregates."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.orders.models import ACTIVE_STATUSES

PERIOD = text("""
WITH calendar AS (
    SELECT CAST(:starts AS timestamptz[]) AS edges
), created AS (
    SELECT status, fulfillment_type, width_bucket(created_at, edges) AS bucket
    FROM orders CROSS JOIN calendar
    WHERE restaurant_id = :rid AND created_at >= :start AND created_at < :stop
), completed AS (
    SELECT o.id, o.total, o.subtotal, o.delivery_fee, h.created_at AS finished,
           width_bucket(h.created_at, edges) AS bucket
    FROM order_status_history h
    JOIN orders o ON o.restaurant_id = h.restaurant_id AND o.id = h.order_id
    CROSS JOIN calendar
    WHERE h.restaurant_id = :rid AND h.new_status = 'COMPLETED'
      AND h.created_at >= :start AND h.created_at < :stop
), counts AS (
    SELECT bucket, count(*) AS created_count FROM created GROUP BY bucket
), sums AS (
    SELECT bucket, sum(total) AS amount, sum(subtotal) AS items, sum(delivery_fee) AS fees
    FROM completed GROUP BY bucket
), series AS (
    SELECT n, coalesce(c.created_count, 0) AS created_count,
           trunc(coalesce(s.amount, 0))::text AS completed_amount,
           trunc(coalesce(s.items, 0))::text AS items_amount,
           trunc(coalesce(s.fees, 0))::text AS delivery_amount
    FROM calendar CROSS JOIN LATERAL generate_subscripts(edges, 1) AS b(n)
    LEFT JOIN counts c ON c.bucket = n
    LEFT JOIN sums s ON s.bucket = n
), sold AS (
    SELECT i.product_id, i.product_name, i.quantity, i.item_total,
           c.finished, i.order_id, i.position
    FROM completed c JOIN order_items i ON i.order_id = c.id AND i.restaurant_id = :rid
), leaders AS (
    SELECT product_id, sum(quantity) AS units, sum(item_total) AS amount
    FROM sold GROUP BY product_id ORDER BY units DESC, amount DESC, product_id LIMIT 5
), names AS (
    SELECT DISTINCT ON (s.product_id) s.product_id, s.product_name
    FROM sold s JOIN leaders USING (product_id)
    ORDER BY s.product_id, s.finished DESC, s.order_id DESC, s.position DESC
), ranked AS (
    SELECT l.product_id, n.product_name AS snapshot_name, p.name AS current_name,
           p.is_active, l.units, trunc(l.amount)::text AS amount
    FROM leaders l JOIN names n USING (product_id)
    LEFT JOIN products p ON p.restaurant_id = :rid AND p.id = l.product_id
    ORDER BY l.units DESC, l.amount DESC, l.product_id
)
SELECT r.timezone, r.currency,
       (SELECT count(*) FROM created) AS created_count,
       (SELECT count(*) FROM created WHERE fulfillment_type = 'DELIVERY') AS deliveries,
       (SELECT count(*) FROM completed) AS completed_count,
       (SELECT coalesce(sum(total), 0) FROM completed) AS amount,
       (SELECT coalesce(sum(subtotal), 0) FROM completed) AS items,
       (SELECT coalesce(sum(delivery_fee), 0) FROM completed) AS fees,
       (SELECT coalesce(max(amount), 0) FROM sums) AS peak,
       (SELECT jsonb_object_agg(status, num) FROM
          (SELECT status, count(*) AS num FROM created GROUP BY status) st) AS statuses,
       (SELECT jsonb_agg(series ORDER BY n) FROM series) AS series,
       (SELECT jsonb_agg(ranked ORDER BY units DESC, amount::numeric DESC, product_id)
        FROM ranked) AS leaders
FROM restaurants r WHERE r.id = :rid AND r.timezone = :zone
""")

LIVE = text("""
WITH recent AS (
    SELECT id, order_number, created_at, fulfillment_type, status, trunc(total)::text AS total
    FROM orders WHERE restaurant_id = :rid ORDER BY created_at DESC, id DESC LIMIT 5
), stopped AS (
    SELECT 'products' AS kind, id, name, sort_order FROM products
    WHERE restaurant_id = :rid AND is_active AND NOT is_available
    UNION ALL
    SELECT 'modifiers', id, name, sort_order FROM modifiers
    WHERE restaurant_id = :rid AND is_active AND NOT is_available
), examples AS (
    SELECT *, row_number() OVER (PARTITION BY kind ORDER BY sort_order, id) AS pos FROM stopped
), lists AS (
    SELECT kind, count(*) AS count,
           jsonb_agg(jsonb_build_object('id', id, 'name', name) ORDER BY pos)
             FILTER (WHERE pos <= 3) AS items
    FROM examples GROUP BY kind
)
SELECT r.timezone, r.currency, statement_timestamp() AS as_of,
       (SELECT count(*) FROM orders
        WHERE restaurant_id = :rid AND status = ANY(CAST(:active AS text[]))) AS active_count,
       (SELECT jsonb_agg(recent ORDER BY created_at DESC, id DESC) FROM recent) AS recent_orders,
       (SELECT jsonb_object_agg(kind, jsonb_build_object('count', count, 'items', items))
        FROM lists) AS stop_list
FROM restaurants r WHERE r.id = :rid
""")


async def period(
    session: AsyncSession,
    rid: UUID,
    zone: str,
    start: datetime,
    stop: datetime,
    starts: list[datetime],
) -> dict[str, Any] | None:
    params = {"rid": rid, "zone": zone, "start": start, "stop": stop, "starts": starts}
    row = (await session.execute(PERIOD, params)).mappings().one_or_none()
    return dict(row) if row else None


async def live(session: AsyncSession, rid: UUID) -> dict[str, Any]:
    params = {"rid": rid, "active": list(ACTIVE_STATUSES)}
    row = (await session.execute(LIVE, params)).mappings().one()
    return dict(row)
