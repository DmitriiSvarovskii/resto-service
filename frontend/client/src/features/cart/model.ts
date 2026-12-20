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

const messages: Record<string, string> = {
  CART_CHANGED: 'Состав корзины изменился.',
  CART_PRICE_CHANGED: 'Стоимость заказа изменилась.',
  CART_EMPTY: 'Корзина пуста.',
  DELIVERY_NOT_AVAILABLE: 'Доставка сейчас недоступна.',
  DINE_IN_NOT_AVAILABLE: 'Заказ в заведении сейчас недоступен.',
  MINIMUM_ORDER_AMOUNT_NOT_REACHED: 'Не достигнута минимальная сумма доставки.',
  IDEMPOTENCY_CONFLICT: 'Эта попытка уже использована. Уточните заказ у ресторана.',
  CART_ITEMS_LIMIT: 'Достигнут лимит позиций. Удалите одно из блюд.',
  CART_UNITS_LIMIT: 'Достигнут лимит количества. Уменьшите заказ.',
  CART_INVALID_ITEMS: 'Исправьте или удалите недоступные позиции.',
  CART_ITEM_NOT_FOUND: 'Позиция уже удалена.',
  PRODUCT_INACTIVE: 'Блюдо снято с продажи.',
  CATEGORY_INACTIVE: 'Раздел меню недоступен.',
  PRODUCT_NOT_FOUND: 'Блюдо больше недоступно.',
  PRODUCT_NOT_AVAILABLE: 'Блюдо временно недоступно.',
  MODIFIER_NOT_AVAILABLE: 'Выбранная добавка недоступна.',
  INVALID_MODIFIERS: 'Выберите добавки заново.',
  RESTAURANT_INACTIVE: 'Заведение недоступно.',
  RESTAURANT_NOT_ACCEPTING_ORDERS: 'Приём заказов приостановлен.',
  NO_FULFILLMENT_METHOD: 'Нет доступных способов получения.',
}

export function issue(code: string) {
  return messages[code] ?? 'Позиция недоступна.'
}

export function failure(error: unknown) {
  if (error instanceof RequestError) {
    if (error.code && Object.hasOwn(messages, error.code)) return issue(error.code)
    if ([401, 403].includes(error.status)) return 'Войдите заново.'
    if (error.status === 422) return 'Проверьте количество и добавки.'
    if (error.status === 409 || error.status === 404) return 'Корзина изменилась. Проверьте состав.'
  }
  return 'Нет подтверждения операции. Проверьте корзину перед повтором.'
}
