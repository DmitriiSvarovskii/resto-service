import { tr, num, locale } from '../../i18n'
import { RequestError } from '../../api/client'
import type { Account } from '../auth/Access'
import type { Mode } from '../restaurant/Restaurant'

export const states = {
  get NEW() { return tr('status.NEW') },
  get CONFIRMED() { return tr('status.CONFIRMED') },
  get PREPARING() { return tr('status.PREPARING') },
  get READY() { return tr('status.READY') },
  get OUT_FOR_DELIVERY() { return tr('status.OUT_FOR_DELIVERY') },
  get COMPLETED() { return tr('status.COMPLETED') },
  get CANCELLED() { return tr('status.CANCELLED') },
  get REJECTED() { return tr('status.REJECTED') },
}
export type Status = keyof typeof states

interface Header {
  id: string
  order_number: number
  created_at: string
  status: Status
  fulfillment_type: Mode
  total: string
}
export interface Summary extends Header { total_items: number; total_units: number; product_names?: string[] }
export interface Page { items: Summary[]; total?: number; page: number; total_pages: number }
export interface Item {
  id: string
  product_name: string
  quantity: number
  unit_total: string
  item_total: string
  modifiers: { id: string; modifier_name: string }[]
}
export interface Order extends Header {
  can_cancel: boolean
  cancellation_deadline_at: string
  delivery_area_id: string | null
  delivery_area_name: string | null
  delivery_address: string | null
  customer_phone: string
  courier_comment: string | null
  customer_comment: string | null
  table_number: string | null
  rejection_reason: string | null
  cancellation_reason: string | null
  items: Item[]
  subtotal: string
  delivery_fee: string
}
export interface History {
  items: { created_at: string; new_status: Status; comment: string | null }[]
}

export const orderPath = (id: string) => '/orders/' + encodeURIComponent(id)
export const fulfillment = (mode: Mode) => mode === 'DELIVERY' ? tr('common.delivery') : tr('common.dine')
const formatter = () => new Intl.DateTimeFormat(locale(), {
  day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit',
})
export const date = (value: string) => formatter().format(new Date(value))

export function interval(status: Status) {
  return ['COMPLETED', 'CANCELLED', 'REJECTED'].includes(status) ? false : 10000
}

export function progress(mode: Mode, status: Status) {
  const steps = ['NEW', 'CONFIRMED', 'PREPARING', 'READY']
  if (mode === 'DELIVERY') steps.push('OUT_FOR_DELIVERY')
  steps.push('COMPLETED')
  const current = steps.indexOf(status) + 1
  return current ? { steps, current } : null
}

export function group(pages: Page[]) {
  const active: Summary[] = []
  const past: Summary[] = []
  const seen = new Set<string>()
  for (const page of pages) {
    for (const row of page.items) {
      if (seen.has(row.id)) continue
      seen.add(row.id)
      const list = interval(row.status) ? active : past
      list.push(row)
    }
  }
  return { active, past }
}

export function names(items: Item[] | string[], total = items.length) {
  const count = total - 2
  const first = items.slice(0, 2).map(item => typeof item === 'string' ? item : item.product_name).join(', ')
  return count > 0 ? tr('orders.more', { items: first, count, units: num(count) }) : first
}

export type WindowInfo = Pick<Order, 'status' | 'can_cancel' | 'cancellation_deadline_at'>
export function seconds(order: WindowInfo, now: number) {
  if (!order.can_cancel || !['NEW', 'CONFIRMED'].includes(order.status)) return 0
  const difference = Date.parse(order.cancellation_deadline_at) - now
  return difference > 0 ? Math.ceil(difference / 1000) : 0
}

export function clock(value: number) {
  return [Math.floor(value / 60), value % 60].map(n => new Intl.NumberFormat(locale(), { minimumIntegerDigits: 2, useGrouping: false }).format(n)).join(':')
}

export function denied(error: unknown) {
  return error instanceof RequestError && [401, 403, 404, 422].includes(error.status)
}

export function message(error: unknown) {
  if (error instanceof RequestError) {
    if (error.status === 401) return tr('orders.expired')
    if (error.status === 403) return tr('orders.denied')
    if (error.code === 'ORDER_CANCELLATION_EXPIRED') return tr('orders.late')
    if (error.code === 'ORDER_CANCELLATION_NOT_ALLOWED') return tr('orders.notAllowed')
    if (error.status === 404 || error.status === 422) return tr('orders.missing')
    if (error.status >= 500) return tr('common.unavailable')
  }
  return tr('orders.error')
}

export async function cancelOrder(client: Account['client'], id: string) {
  try {
    const order = await client.authorized<Order>('post', orderPath(id) + '/cancel')
    if (order?.status !== 'CANCELLED') throw new Error('Unconfirmed cancellation')
    return { order, notice: '' }
  } catch (error) {
    // Never replay the write. A timeout may mean the server already committed.
    const order = await client.authorized<Order>('get', orderPath(id))
    return { order, error, notice: order.status === 'CANCELLED' ? '' : message(error) }
  }
}
