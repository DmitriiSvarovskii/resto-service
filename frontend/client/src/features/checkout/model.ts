import { currentLanguage, tr, num } from '../../i18n'
import { RequestError } from '../../api/client'
import type { Status } from '../orders/model'
import type { Account } from '../auth/Access'
import { issue, knownIssue, remaining, type Cart } from '../cart/model'
import { rupees } from '../catalog/model'
import { modes, type Mode, type Restaurant } from '../restaurant/Restaurant'

export interface Point { lat: number; lng: number }
export interface Draft {
  phone: string
  address: string
  point?: Point
  courier: string
  table: string
  comment: string
}
export function blank(phone = ''): Draft {
  return { phone, address: '', courier: '', table: '', comment: '' }
}

export interface Preview {
  delivery_area_id?: string | null
  fulfillment_type: Mode
  cart_version: number
  subtotal: string
  delivery_fee: string
  total: string
  minimum_delivery_order_amount: string
  issues: string[]
  can_checkout: boolean
}

export interface Receipt { id: string; order_number: number; status: Status; total: string }

export function validate(draft: Draft, mode: Mode) {
  const errors: Partial<Record<keyof Draft, string>> = {}
  const phone = draft.phone.trim()
  if (!phone) errors.phone = tr('checkout.phoneError')
  else if ([...phone].length > 40) errors.phone = tr('checkout.length', { limit: num(40) })
  else if (phone.includes('\0')) errors.phone = tr('checkout.invalid')
  if (mode === 'DELIVERY') {
    if (!draft.address.trim()) errors.address = tr('checkout.addressError')
    if (!draft.point || !(Math.abs(draft.point.lat) <= 90 && Math.abs(draft.point.lng) <= 180)) {
      errors.point = tr('checkout.pointError')
    }
  }
  const fields: (keyof Omit<Draft, 'point' | 'phone'>)[] = mode === 'DELIVERY'
    ? ['address', 'courier', 'comment'] : ['table', 'comment']
  for (const field of fields) {
    const limit = field === 'table' ? 20 : 500
    const text = draft[field].trim()
    if ([...text].length > limit) errors[field] = tr('checkout.length', { limit: num(limit) })
    if (text.includes('\0')) errors[field] = tr('checkout.invalid')
  }
  return errors
}

export function barrier(cart?: Cart, place?: Restaurant, mode?: Mode, minimum?: string) {
  if (!cart?.items.length) return tr('checkout.cartEmpty')
  if (!place) return tr('checkout.terms')
  if (!place.is_active || !place.settings.accepting_orders) return tr('checkout.paused')
  if (place.hours_status && !place.hours_status.current) return tr('errors.RESTAURANT_CLOSED')
  if (!mode || !modes(place.settings).includes(mode)) return tr('checkout.method')
  if (!cart.can_checkout || cart.items.some(row => !row.is_available)) {
    return cart.issues.map(issue).join(' ') || tr('checkout.available')
  }
  const gap = remaining(cart.subtotal, mode === 'DELIVERY' ? minimum ?? place.settings.minimum_delivery_order_amount : undefined)
  return gap ? tr('cart.gap', { amount: rupees(gap) }) : ''
}

export function consistent(cart: Cart, quote: Preview, mode: Mode) {
  return quote.fulfillment_type === mode && quote.cart_version === cart.version &&
    quote.subtotal === cart.subtotal && cart.issues.every(code => quote.issues.includes(code)) &&
    quote.issues.every(code => cart.issues.includes(code) || [
      'MINIMUM_ORDER_AMOUNT_NOT_REACHED', 'DELIVERY_NOT_AVAILABLE', 'DINE_IN_NOT_AVAILABLE',
    ].includes(code))
}

export function requestBody(d: Draft, q: Preview) {
  if (!q.can_checkout || Object.keys(validate(d, q.fulfillment_type)).length) throw new Error('Invalid checkout')
  const common = {
    fulfillment_type: q.fulfillment_type, customer_phone: d.phone.trim(),
    ...(d.comment.trim() && { customer_comment: d.comment.trim() }),
    cart_version: q.cart_version, expected_subtotal: q.subtotal,
    expected_delivery_fee: q.delivery_fee, expected_total: q.total,
  }
  return q.fulfillment_type === 'DELIVERY' ? {
    ...common, ...(q.delivery_area_id ? { delivery_area_id: q.delivery_area_id } : {}),
    delivery_address: d.address.trim(), delivery_latitude: String(d.point!.lat),
    delivery_longitude: String(d.point!.lng),
    ...(d.courier.trim() && { courier_comment: d.courier.trim() }),
  } : { ...common, ...(d.table.trim() && { table_number: d.table.trim() }) }
}

export function explain(error: unknown) {
  if (error instanceof RequestError) {
    if (error.status === 401 || error.status === 403) return tr('auth.expired')
    if (error.status === 422) return tr('checkout.details')
    if (error.status === 409) return knownIssue(error.code) ?? tr('checkout.changed')
    if (error.status >= 500) return tr('common.unavailable')
  }
  return tr('common.network')
}

// A key is bound to an immutable body. Only an explicit retry can resend it.
export function orderAttempt(client: Account['client'], draft: Draft, quote: Preview, refresh: () => Promise<unknown>) {
  const key = crypto.randomUUID()
  const language = currentLanguage()
  const body = Object.freeze(requestBody(draft, quote))
  let busy = false
  let finished = false
  return async () => {
    if (busy || finished) return
    busy = true
    try {
      const result = await client.authorized<Receipt>('post', '/orders', body, undefined, key, language)
      if (!result?.id || !result.order_number || !result.status || result.total == null) throw new Error()
      finished = true
      // A failed cart read cannot turn a confirmed order into another attempt.
      await refresh().catch(() => undefined)
      const { id, order_number, status, total } = result
      return { id, order_number, status, total }
    } catch (error) {
      if (error instanceof RequestError && [409, 422].includes(error.status)) finished = true
      throw error
    } finally { busy = false }
  }
}
