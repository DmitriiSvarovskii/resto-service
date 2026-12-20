import { afterEach, expect, it, vi } from 'vitest'
import { http, RequestError, session } from '../../api/client'
import type { Cart } from '../cart/model'
import {
  blank, consistent, explain, orderAttempt, requestBody, validate, type Preview,
} from './model'

const draft = {
  ...blank('+44 (20) 7946-0018'), address: '  Улица, 1  ', point: { lat: 0, lng: -12.5 },
  table: ' 12 ', comment: ' Без соли ', courier: ' Позвоните ',
}
const quote: Preview = {
  fulfillment_type: 'DELIVERY', subtotal: '1580', total: '1780', delivery_fee: '200',
  minimum_delivery_order_amount: '1000', cart_version: 12, can_checkout: true, issues: [],
}
const dine: Preview = { ...quote, fulfillment_type: 'DINE_IN', delivery_fee: '0', total: '1580' }
const original = http.defaults.adapter
afterEach(() => { http.defaults.adapter = original })

it('validates required fields and lengths only for the selected method', () => {
  expect(Object.keys(validate(blank(), 'DELIVERY'))).toEqual(['phone', 'address', 'point'])
  expect(validate(blank(draft.phone), 'DINE_IN')).toEqual({})
  expect(validate({ ...draft, table: '1'.repeat(21) }, 'DINE_IN')).toHaveProperty('table')
  expect(validate({ ...draft, table: '1'.repeat(21) }, 'DELIVERY')).toEqual({})
  expect(validate({ ...draft, courier: 'a'.repeat(501) }, 'DELIVERY')).toHaveProperty('courier')
  expect(validate({ ...draft, point: { lat: 91, lng: 0 } }, 'DELIVERY')).toHaveProperty('point')
})

it('switches fulfillment without leaking irrelevant fields or recalculating prices', () => {
  const common = { customer_phone: draft.phone, customer_comment: 'Без соли', cart_version: 12, expected_subtotal: '1580' }
  expect(requestBody(draft, quote)).toEqual({
    ...common, fulfillment_type: 'DELIVERY', expected_delivery_fee: '200', expected_total: '1780',
    delivery_address: 'Улица, 1', delivery_latitude: '0', delivery_longitude: '-12.5', courier_comment: 'Позвоните',
  })
  expect(requestBody(draft, dine)).toEqual({
    ...common, fulfillment_type: 'DINE_IN', expected_delivery_fee: '0', expected_total: '1580', table_number: '12',
  })
  expect(requestBody(blank(draft.phone), dine)).not.toHaveProperty('table_number')
})

it('rejects stale, mismatched and unavailable previews', () => {
  const cart: Cart = { version: 12, items: [], subtotal: '1580', total_units: 1, can_checkout: true, issues: [] }
  expect(consistent(cart, quote, 'DELIVERY')).toBe(true)
  expect(consistent(cart, quote, 'DINE_IN')).toBe(false)
  expect(consistent({ ...cart, version: 13 }, quote, 'DELIVERY')).toBe(false)
  expect(consistent({ ...cart, subtotal: '1590' }, quote, 'DELIVERY')).toBe(false)
  const blocked = { ...quote, can_checkout: false, issues: ['CART_INVALID_ITEMS'] }
  expect(consistent(cart, blocked, 'DELIVERY')).toBe(false)
  expect(() => requestBody(draft, blocked)).toThrow()
})

function server(failure: number) {
  const calls: { key: unknown; body: string }[] = []
  const receipt = { id: 'real-id', order_number: 123, status: 'NEW', total: '1780' }
  http.defaults.adapter = async config => {
    const response = { config, headers: {}, statusText: 'OK', status: 200 }
    if (config.url === '/auth/telegram') return { ...response, data: { access_token: 'test' } }
    calls.push({ key: config.headers.get('Idempotency-Key'), body: config.data })
    if (calls.length === 1) {
      if (!failure) throw new Error('offline')
      throw { isAxiosError: true, response: { status: failure, data: { error: { code: 'CART_PRICE_CHANGED' } } } }
    }
    return { ...response, data: receipt }
  }
  const refresh = vi.fn(async () => undefined)
  const create = () => orderAttempt(session(() => 'signed'), draft, quote, refresh)
  return { calls, receipt, refresh, create }
}

it('blocks double submission and replays the same body and key only on explicit retry', async () => {
  const api = server(0)
  const send = api.create()
  const pending = send()
  expect(await send()).toBeUndefined()
  await expect(pending).rejects.toMatchObject({ status: 0 })
  expect(api.calls).toHaveLength(1)
  expect(api.refresh).not.toHaveBeenCalled()
  expect(await send()).toEqual(api.receipt)
  expect(api.calls[0].key).toBeTruthy()
  expect(api.calls[1]).toEqual(api.calls[0])
  expect(api.refresh).toHaveBeenCalledOnce()
  expect(await send()).toBeUndefined()
  expect(api.calls).toHaveLength(2)
})

it('requires a new attempt after a price conflict', async () => {
  const api = server(409)
  const send = api.create()
  await expect(send()).rejects.toMatchObject({ code: 'CART_PRICE_CHANGED' })
  expect(explain(new RequestError(409, 'CART_PRICE_CHANGED'))).toContain('Стоимость')
  expect(await send()).toBeUndefined()
  expect(api.calls).toHaveLength(1)
  await api.create()()
  expect(api.calls[1].key).not.toEqual(api.calls[0].key)
})
