import { tr } from '../../i18n'
import type { Product } from '../catalog/model'
import { RequestError } from '../../api/client'

export interface Line {
  id: string
  product_id: string
  product_name: string
  image_url: string | null
  selected_modifiers: { id: string; name: string; price_delta: string }[]
  quantity: number
  unit_total: string
  previous_unit_total: string | null
  item_total: string
  is_available: boolean
  issues: string[]
}

export interface Cart {
  version: number
  items: Line[]
  subtotal: string
  total_units: number
  can_checkout: boolean
  issues: string[]
}

export type Group = Product['modifier_groups'][number]

export function select(group: Group, ids: string[], id: string) {
  const single = group.max_selections === 1
  const rest = ids.filter(value => !group.modifiers.some(m => m.id === value))
  if (!id && single && !group.min_selections) return rest
  if (!group.modifiers.some(m => m.id === id && m.is_available)) return ids
  if (ids.includes(id)) return single ? ids : ids.filter(value => value !== id)
  const base = single ? rest : ids
  if (base.length >= 256 || base.length - rest.length >= group.max_selections) return ids
  return [...base, id]
}

export function preview(product: Product, ids: string[], quantity: number) {
  let price = BigInt(product.price)
  let valid = product.is_available && ids.length <= 256 && new Set(ids).size === ids.length
  let found = 0
  for (const group of product.modifier_groups) {
    const chosen = group.modifiers.filter(m => ids.includes(m.id) && m.is_available)
    found += chosen.length
    if (chosen.length < group.min_selections || chosen.length > group.max_selections) valid = false
    for (const m of chosen) price += BigInt(m.price_delta)
  }
  return { valid: valid && found === ids.length, total: price * BigInt(quantity) }
}

export function remaining(subtotal: string, minimum?: string) {
  const gap = BigInt(minimum ?? '0') - BigInt(subtotal)
  return gap > 0n ? gap : 0n
}

const messages = {
  CART_CHANGED: 'errors.CART_CHANGED',
  CART_PRICE_CHANGED: 'errors.CART_PRICE_CHANGED',
  CART_EMPTY: 'errors.CART_EMPTY',
  DELIVERY_NOT_AVAILABLE: 'errors.DELIVERY_NOT_AVAILABLE',
  DINE_IN_NOT_AVAILABLE: 'errors.DINE_IN_NOT_AVAILABLE',
  MINIMUM_ORDER_AMOUNT_NOT_REACHED: 'errors.MINIMUM_ORDER_AMOUNT_NOT_REACHED',
  IDEMPOTENCY_CONFLICT: 'errors.IDEMPOTENCY_CONFLICT',
  CART_ITEMS_LIMIT: 'errors.CART_ITEMS_LIMIT',
  CART_UNITS_LIMIT: 'errors.CART_UNITS_LIMIT',
  CART_INVALID_ITEMS: 'errors.CART_INVALID_ITEMS',
  CART_ITEM_NOT_FOUND: 'errors.CART_ITEM_NOT_FOUND',
  PRODUCT_INACTIVE: 'errors.PRODUCT_INACTIVE',
  CATEGORY_INACTIVE: 'errors.CATEGORY_INACTIVE',
  PRODUCT_NOT_FOUND: 'errors.PRODUCT_NOT_FOUND',
  PRODUCT_NOT_AVAILABLE: 'errors.PRODUCT_NOT_AVAILABLE',
  MODIFIER_NOT_AVAILABLE: 'errors.MODIFIER_NOT_AVAILABLE',
  INVALID_MODIFIERS: 'errors.INVALID_MODIFIERS',
  DELIVERY_AREA_REQUIRED: 'area.choose',
  DELIVERY_AREA_UNAVAILABLE: 'area.unavailable',
  RESTAURANT_CLOSED: 'errors.RESTAURANT_CLOSED',
  RESTAURANT_INACTIVE: 'errors.RESTAURANT_INACTIVE',
  RESTAURANT_NOT_ACCEPTING_ORDERS: 'errors.RESTAURANT_NOT_ACCEPTING_ORDERS',
  NO_FULFILLMENT_METHOD: 'errors.NO_FULFILLMENT_METHOD',
} as const

export function knownIssue(code?: string) {
  return code && Object.hasOwn(messages, code) ? tr(messages[code as keyof typeof messages]) : undefined
}

export function issue(code: string) {
  return knownIssue(code) ?? tr('cart.invalid')
}

export function failure(error: unknown) {
  if (error instanceof RequestError) {
    if (error.code && Object.hasOwn(messages, error.code)) return issue(error.code)
    if ([401, 403].includes(error.status)) return tr('auth.again')
    if (error.status === 422) return tr('cart.check')
    if (error.status === 409 || error.status === 404) return tr('cart.changed')
  }
  return tr('cart.unknown')
}
