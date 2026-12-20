import { QueryClient } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { http, session } from '../../api/client'
import type { Product } from '../catalog/model'
import { issue, preview, remaining, select, type Cart, type Line } from './model'
import { writer } from './useCart'

const modifiers = ['a', 'b', 'c', 'd'].map((id, i) => ({
  id, name: id, is_available: i !== 3, price_delta: String(i * 35),
}))
const required = { id: 'g', name: 'Тесто', min_selections: 1, max_selections: 1, modifiers }
const extra = { ...required, id: 'e', min_selections: 0, max_selections: 2,
  modifiers: modifiers.map(m => ({ ...m, id: 'e' + m.id })) }
const dish: Product = {
  id: 'p', category_id: 'c', name: 'Пицца', weight: null, image_url: null,
  price: '500', is_available: true, modifier_groups: [required, extra],
}

it('requires a choice, replaces radio selections and permits clearing optional ones', () => {
  expect(preview(dish, [], 1).valid).toBe(false)
  const ids = select(required, ['a'], 'b')
  expect(ids).toEqual(['b'])
  expect(select(required, ids, '')).toEqual(ids)
  expect(select({ ...required, min_selections: 0 }, ids, '')).toEqual([])
  expect(preview(dish, ids, 2)).toEqual({ valid: true, total: 1070n })
  expect(select(required, ids, 'd')).toEqual(ids)
  expect(preview(dish, ['d'], 1).valid).toBe(false)
})

it('caps multiple choices, permits deselection and computes whole rubles', () => {
  const ids = select(extra, ['a', 'eb'], 'ec')
  expect(select(extra, ids, 'ea')).toEqual(ids)
  expect(select(extra, ids, 'eb')).toEqual(['a', 'ec'])
  expect(preview(dish, ids, 3)).toEqual({ valid: true, total: 1815n })
  expect(preview(dish, [...ids, 'ea'], 1).valid).toBe(false)
  expect(preview({ ...dish, is_available: false }, ids, 1).valid).toBe(false)
})

it('uses only the delivery minimum and server subtotal', () => {
  expect(remaining('710', '1000')).toBe(290n)
  expect(remaining('1001', '1000')).toBe(0n)
  expect(remaining('710')).toBe(0n)
})

const line: Line = {
  id: 'one', product_id: 'p', product_name: 'Пицца', image_url: null, selected_modifiers: [],
  quantity: 1, unit_total: '500', previous_unit_total: null, item_total: '500', is_available: true, issues: [],
}
const empty: Cart = { version: 0, items: [], total_units: 0, subtotal: '0', can_checkout: false, issues: ['CART_EMPTY'] }
const first: Cart = { version: 1, items: [line], total_units: 1, subtotal: '500', can_checkout: true, issues: [] }
const original = http.defaults.adapter
afterEach(() => { http.defaults.adapter = original })

function setup(initial: Cart, ...responses: (Cart | Error)[]) {
  const cache = new QueryClient()
  const key = ['cart', 'user']
  cache.setQueryData(key, initial)
  const notify = vi.fn()
  const calls: unknown[] = []
  http.defaults.adapter = async config => {
    let data: unknown = { access_token: 'test' }
    if (config.url !== '/auth/telegram') {
      calls.push([config.method, config.url, config.data && JSON.parse(config.data)])
      data = responses.shift()
      if (data instanceof Error) throw data
    }
    return { data, status: 200, statusText: 'OK', headers: {}, config }
  }
  return { write: writer(cache, 'user', session(() => 'test'), notify),
    current: () => cache.getQueryData<Cart>(key), calls, notify }
}

it('serializes quick taps using each confirmed quantity and deletes the final unit', async () => {
  const two = { ...first, version: 2, total_units: 2, subtotal: '1000',
    items: [{ ...line, quantity: 2, item_total: '1000' }] }
  const api = setup(empty, first, two, { ...first, version: 3 }, { ...empty, version: 4 })
  await api.write({ add: 'p', ids: [], quantity: 1 })
  await Promise.all([1, -1, -1].map(delta => api.write({ line, delta })))
  expect(api.calls).toEqual([
    ['post', '/cart/items', { product_id: 'p', quantity: 1, modifier_ids: [] }],
    ['patch', '/cart/items/one', { quantity: 2 }],
    ['patch', '/cart/items/one', { quantity: 1 }],
    ['delete', '/cart/items/one', undefined],
  ])
  expect(api.current()?.items).toEqual([])
})

it('keeps distinct rows and accepts a server merge after a single edit', async () => {
  const other = { ...line, id: 'two', selected_modifiers: [modifiers[0]] }
  const split = { ...first, version: 2, total_units: 2, subtotal: '1000', items: [line, other] }
  const merged = { ...split, version: 3, items: [{ ...other, quantity: 2, item_total: '1000' }] }
  const api = setup(first, split, merged, { ...empty, version: 4 })
  await api.write({ add: 'p', ids: ['a'], quantity: 1 })
  expect(api.current()?.items.map(row => row.id)).toEqual(['one', 'two'])
  await api.write({ edit: 'one', ids: ['a'], quantity: 1 })
  expect(api.calls[1]).toEqual(['patch', '/cart/items/one', { quantity: 1, modifier_ids: ['a'] }])
  expect(api.current()).toEqual(merged)
  await api.write({ clear: true })
  expect(api.calls[2]).toEqual(['delete', '/cart', undefined])
})

it('reconciles a lost POST response without replaying it or queued actions', async () => {
  const api = setup(empty, new Error('offline'), first)
  const add = { add: 'p', ids: [], quantity: 1 }
  await Promise.all([api.write(add), api.write(add)])
  expect(api.calls).toHaveLength(2)
  expect(api.calls[1]).toEqual(['get', '/cart', undefined])
  expect(api.current()).toEqual(first)
  expect(api.notify).toHaveBeenLastCalledWith(expect.stringContaining('Нет подтверждения'))
})

it('keeps invalid rows excluded by the server after a limit error', async () => {
  const error = Object.assign(new Error(), { isAxiosError: true,
    response: { status: 409, data: { error: { code: 'CART_UNITS_LIMIT' } } } })
  const invalid = { ...first, can_checkout: false, subtotal: '0', issues: ['CART_INVALID_ITEMS'],
    items: [{ ...line, issues: ['MODIFIER_NOT_AVAILABLE'], is_available: false }] }
  const api = setup(first, error, invalid)
  await api.write({ line, delta: 1 })
  expect(api.notify).toHaveBeenLastCalledWith(issue('CART_UNITS_LIMIT'))
  expect(api.current()).toEqual(invalid)
})

it('ignores a lower version and blocks further writes if reconciliation fails', async () => {
  const api = setup(first, empty, new Error(), new Error())
  await api.write({ line, delta: 1 })
  expect(api.current()).toEqual(first)
  await api.write({ line, delta: 1 })
  expect(await api.write({ clear: true })).toBe(false)
  expect(api.calls).toHaveLength(3)
})
