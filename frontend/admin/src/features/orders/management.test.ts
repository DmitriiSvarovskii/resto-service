import { QueryClient, QueryObserver } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/http'
import { rubles } from '@/utils'
import { actions, exclusive, failure, listOptions, refreshOrder, statusRequest } from './management'

describe('order management', () => {
  it('uses the server actions for READY delivery and dine-in', () => {
    expect(actions(['OUT_FOR_DELIVERY'])).toEqual([
      { status: 'OUT_FOR_DELIVERY', label: 'Передать в доставку' },
    ])
    expect(actions(['COMPLETED'])).toEqual([{ status: 'COMPLETED', label: 'Завершить заказ' }])
    expect(actions(['CONFIRMED', 'REJECTED']).map(item => item.status)).toEqual(['CONFIRMED', 'REJECTED'])
  })

  it.each(['COMPLETED', 'REJECTED', 'CANCELLED'])('renders no actions for %s with empty permissions', () => {
    expect(actions([])).toEqual([])
  })

  it('uses the status endpoint and only sends a reason on rejection', () => {
    expect(statusRequest('id', 'READY', 'unused')).toEqual({
      path: '/orders/id/status', body: { status: 'READY' },
    })
    expect(statusRequest('id', 'REJECTED', ' Нет блюда ').body).toEqual({
      status: 'REJECTED', reason: 'Нет блюда',
    })
  })

  it('counts Unicode characters and validates rejection text', () => {
    for (const reason of ['', '   ', 'x'.repeat(501), 'x\0']) {
      expect(() => statusRequest('id', 'REJECTED', reason)).toThrow()
    }
    expect(() => statusRequest('id', 'REJECTED', '🍕'.repeat(500))).not.toThrow()
  })

  it('distinguishes conflict, validation and lost responses', () => {
    expect(failure(new ApiError(409, 'INVALID_ORDER_STATUS_TRANSITION'))).toContain('уже изменён')
    expect(failure(new ApiError(422, 'REJECTION_REASON_REQUIRED'))).toContain('причину')
    expect(failure(new ApiError(0, 'NETWORK'))).toContain('неизвестен')
  })

  it('blocks double submission and does not retry failed writes', async () => {
    const guard = exclusive()
    const send = vi.fn(async () => { throw new Error('timeout') })
    await Promise.allSettled([guard(send), guard(send)])
    expect(send).toHaveBeenCalledTimes(1)
    await expect(guard(send)).rejects.toThrow('timeout')
    expect(send).toHaveBeenCalledTimes(2)
  })

  it('invalidates related views without changing another order', async () => {
    const client = new QueryClient()
    const keys = [['orders', 'recent'], ['orders', 'filtered'], ['order', '1'], ['history', '1']]
    for (const key of [...keys, ['order', '2']]) client.setQueryData(key, true)
    await refreshOrder(client, '1')
    for (const key of keys) expect(client.getQueryState(key)?.isInvalidated).toBe(true)
    expect(client.getQueryState(['order', '2'])?.isInvalidated).toBe(false)
    client.clear()
  })

  it('retains the page and filters when reloading the same observer', async () => {
    const options = listOptions(3, false, 'READY', 'DELIVERY', '')
    expect(options.refetchInterval).toBe(15000)
    expect(options.refetchIntervalInBackground).toBe(false)
    expect(options.refetchOnWindowFocus).toBe('always')
    const client = new QueryClient()
    const observer = new QueryObserver(client, { ...options, queryFn: ({ queryKey }) => queryKey[1] })
    const first = await observer.refetch()
    const again = await observer.refetch()
    expect(first.data).toMatchObject({ page: 3, status: 'READY', fulfillment_type: 'DELIVERY' })
    expect(again.data).toEqual(first.data)
    expect(listOptions(1, false, '', '', '42').queryKey[1].order_number).toBe('42')
    client.clear()
  })

  it('formats the historical total in whole rubles', () => {
    expect(rubles('257000100000').replace(/\s/g, '')).toBe('257000100000₽')
    expect(rubles('0')).toBe('0 ₽')
  })
})
