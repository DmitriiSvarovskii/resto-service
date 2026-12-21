import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, expect, it } from 'vitest'
import { http, session } from '../../api/client'
import { Contents } from './OrderDetails'
import {
  cancelOrder, clock, group, interval, names, orderPath, progress, seconds, states,
  type Order, type Status, type Summary,
} from './model'

const original = http.defaults.adapter
afterEach(() => { http.defaults.adapter = original })

const created = '2026-12-20T14:35:00Z'
const order: Order = {
  id: 'bee3bd43-e087-4854-938e-51751fd2ec26', order_number: 125, status: 'NEW',
  created_at: created, cancellation_deadline_at: '2026-12-20T14:40:00Z', can_cancel: true,
  fulfillment_type: 'DELIVERY', customer_phone: '+12025550123', delivery_address: 'Дом 1',
  delivery_area_id: null, delivery_area_name: null,
  table_number: null, cancellation_reason: null, rejection_reason: null,
  customer_comment: null, courier_comment: null, subtotal: '1580', delivery_fee: '200', total: '1780',
  items: [{ id: 'line', product_name: 'Пицца', quantity: 2, unit_total: '790', item_total: '1580',
    modifiers: [{ id: 'option', modifier_name: 'Сыр' }] }],
}

it('uses customer labels and fulfillment-specific progress', () => {
  expect(states.NEW).toBe('Ожидает подтверждения')
  expect(states.OUT_FOR_DELIVERY).toBe('Передан в доставку')
  expect(progress('DELIVERY', 'OUT_FOR_DELIVERY')?.current).toBe(5)
  expect(progress('DELIVERY', 'COMPLETED')?.steps).toHaveLength(6)
  expect(progress('DINE_IN', 'COMPLETED')?.steps).not.toContain('OUT_FOR_DELIVERY')
  expect(progress('DINE_IN', 'COMPLETED')?.current).toBe(5)
  expect(progress('DELIVERY', 'CANCELLED')).toBeNull()
  expect(progress('DINE_IN', 'REJECTED')).toBeNull()
})

it('groups loaded pages in server order and removes overlaps', () => {
  const row = (status: Status): Summary => ({ ...order, id: status, status, total_items: 1, total_units: 2 })
  const { active, past } = group([
    { items: [row('COMPLETED'), row('NEW'), row('REJECTED')], page: 1, total_pages: 2 },
    { items: [row('REJECTED'), row('PREPARING'), row('CANCELLED')], page: 2, total_pages: 2 },
  ])
  expect(active.map(r => r.id)).toEqual(['NEW', 'PREPARING'])
  expect(past.map(r => r.id)).toEqual(['COMPLETED', 'REJECTED', 'CANCELLED'])
})

it('renders snapshot names and amounts without a catalog or restaurant query', () => {
  const html = renderToStaticMarkup(createElement(Contents, { order })).replace(/[\u00a0\u202f]/g, ' ')
  expect(html).toContain('Пицца')
  expect(html).toContain('Сыр')
  expect(html).toContain('2 × 790 ₽')
  expect(html).toMatch(/1 ?580 ₽/)
  expect(html).toContain('200 ₽')
  expect(html).toMatch(/1 ?780 ₽/)
  expect(names(Array(4).fill(order.items[0]))).toBe('Пицца, Пицца и ещё 2 позиции')
})

it('recomputes the deadline on resume and respects server and administrator decisions', () => {
  const deadline = Date.parse(order.cancellation_deadline_at)
  expect(clock(seconds(order, deadline - 204000))).toBe('03:24')
  expect(seconds(order, deadline - 5)).toBe(1)
  expect(seconds(order, deadline)).toBe(0)
  expect(seconds(order, deadline + 10000)).toBe(0)
  expect(seconds({ ...order, status: 'CONFIRMED' }, deadline - 5000)).toBe(5)
  expect(seconds({ ...order, status: 'PREPARING' }, deadline - 5000)).toBe(0)
  expect(seconds({ ...order, can_cancel: false }, deadline - 5000)).toBe(0)
  expect(interval('READY')).toBe(10000)
  expect(interval('COMPLETED')).toBe(false)
  expect(interval('CANCELLED')).toBe(false)
  expect(interval('REJECTED')).toBe(false)
})

function server(failure?: number) {
  const calls: string[] = []
  http.defaults.adapter = async config => {
    const response = { config, headers: {}, status: 200, statusText: 'OK' }
    if (config.url === '/auth/telegram') return { ...response, data: { access_token: 'test' } }
    calls.push(config.method + ' ' + config.url)
    if (config.method === 'post' && failure !== undefined) {
      if (!failure) throw new Error('offline')
      throw { isAxiosError: true, response: {
        status: failure, data: { error: { code: 'ORDER_CANCELLATION_NOT_ALLOWED' } },
      } }
    }
    return { ...response, data: { ...order, can_cancel: false, status: failure ? 'PREPARING' : 'CANCELLED' } }
  }
  return { calls, client: session(() => 'signed') }
}

it('links the real checkout ID and uses the confirmed cancellation response', async () => {
  const api = server()
  expect(orderPath(order.id)).toBe('/orders/bee3bd43-e087-4854-938e-51751fd2ec26')
  const result = await cancelOrder(api.client, order.id)
  expect(result.order.status).toBe('CANCELLED')
  expect(api.calls).toEqual(['post /orders/' + order.id + '/cancel'])
})

it('reads the new status after an administrator wins a cancellation race', async () => {
  const api = server(409)
  const result = await cancelOrder(api.client, order.id)
  expect(result.notice).toContain('уже нельзя')
  expect(result.order.status).toBe('PREPARING')
  expect(result.order.can_cancel).toBe(false)
})

it('reconciles an uncertain cancellation with GET without replaying POST', async () => {
  const api = server(0)
  const result = await cancelOrder(api.client, order.id)
  expect(api.calls).toEqual(['post /orders/' + order.id + '/cancel', 'get /orders/' + order.id])
  expect(result.order.status).toBe('CANCELLED')
  expect(result.notice).toBe('')
})
