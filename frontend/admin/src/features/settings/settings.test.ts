import { zodResolver } from '@hookform/resolvers/zod'
import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/http'
import { exclusive } from '@/utils'
import { changes, checkConflict, confirmed, draftValues, fields, flagPatch, forms, legacyDuration,
  locationFields, restaurantKey, type Restaurant } from './model'
import { passwordSchema, replacePassword } from './password'

const restaurant: Restaurant = {
  timezone: 'Europe/Moscow', id: 'one', name: 'Кафе', address: null, phone: null, description: null, currency: 'RUB',
  latitude: null, longitude: null, is_active: true,
  settings: {
    delivery_pricing_mode: 'FIXED', delivery_areas: [],
    working_hours: null,
    average_delivery_time_minutes: null,
    accepting_orders: true, delivery_enabled: false, dine_in_enabled: true,
    cancellation_timeout_seconds: 307, delivery_fee: '200', minimum_delivery_order_amount: '1000',
    max_cart_items: 10, max_cart_units: 25,
  },
}

describe('restaurant settings', () => {
  it('preserves coordinate error paths and only patches normalized changes', () => {
    const original = fields('info', restaurant)
    const result = forms.info.safeParse({ ...original, latitude: '55,5' })
    expect(result.error?.issues).toMatchObject([
      { path: ['longitude'], message: 'Укажите обе координаты или очистите обе.' },
    ])
    const updated = forms.info.parse({ ...original, latitude: '55,5', longitude: '37,25', address: ' ' })
    expect(updated.address).toBeNull()
    expect(changes(forms.info.parse(original), updated)).toEqual({ latitude: '55.5', longitude: '37.25' })
  })

  it('keeps money as decimal strings and transforms counts and timeout to numbers', () => {
    const before = forms.delivery.parse(fields('delivery', restaurant))
    const after = forms.delivery.parse({ delivery_fee: '000201', minimum_delivery_order_amount: '01000' })
    expect(changes(before, after)).toEqual({ delivery_fee: '201' })
    expect(forms.cart.parse({ max_cart_items: '10', max_cart_units: '25' }))
      .toEqual({ max_cart_items: 10, max_cart_units: 25 })
    expect(forms.cancellation.parse({ minutes: '15' })).toEqual({ cancellation_timeout_seconds: 900 })
  })

  it('patches just the timezone and invalidates every analytics range', async () => {
    const client = new QueryClient()
    const current = fields('info', restaurant)
    const updated = { ...restaurant, timezone: 'Asia/Tomsk' }
    expect(changes(forms.info.parse(current), forms.info.parse(fields('info', updated))))
      .toEqual({ timezone: updated.timezone })
    const keys = [['analytics', 'period', 'today'], ['analytics', 'live']]
    for (const key of keys) client.setQueryData(key, true)
    await confirmed(client, updated)
    for (const key of keys) expect(client.getQueryState(key)?.isInvalidated).toBe(true)
    client.clear()
  })
  it('validates contact information and coordinate pairs without rounding', () => {
    const info = fields('info', restaurant)
    expect(forms.info.parse({ ...info, latitude: '-90', longitude: '180' }).latitude).toBe('-90')
    expect(forms.info.parse({ ...info, latitude: '0,5', longitude: '0' }).latitude).toBe('0.5')
    for (const changes of [{ name: ' ' }, { name: 'a'.repeat(201) }, { phone: '1'.repeat(41) }, { address: 'a'.repeat(501) },
      { latitude: '0' }, { latitude: '-90.000000000000001', longitude: '0' }, { latitude: '0', longitude: '181' }]) {
      expect(forms.info.safeParse({ ...info, ...changes }).success).toBe(false)
    }
  })
  it('uses exact monetary limits', () => {
    const values = { delivery_fee: '100000', minimum_delivery_order_amount: '1000000' }
    expect(forms.delivery.parse(values)).toEqual(values)
    for (const delivery_fee of ['100001', '-1', '1.0', '1e3', '1,5', '']) {
      expect(forms.delivery.safeParse({ ...values, delivery_fee }).success).toBe(false)
    }
    expect(forms.delivery.safeParse({ ...values, minimum_delivery_order_amount: '1000001' }).success).toBe(false)
  })
  it.each([[0, 0], [5, 300], [7, 420], [15, 900], [35791394, 2147483640]])(
    'saves %i whole minutes as %i seconds', (minutes, seconds) => {
      const input = fields('cancellation', {
        ...restaurant, settings: { ...restaurant.settings, cancellation_timeout_seconds: seconds },
      })
      expect(input).toEqual({ minutes: String(minutes) })
      expect(forms.cancellation.parse(input)).toEqual({ cancellation_timeout_seconds: seconds })
      expect(legacyDuration(seconds)).toBe('')
    })
  it.each(['', '-1', '1.5', '7,5', '1e3', '35791395'])('rejects invalid minutes %s', minutes => {
    expect(forms.cancellation.safeParse({ minutes }).success).toBe(false)
  })
  it('leaves legacy residual seconds untouched until explicitly replaced', () => {
    expect(fields('cancellation', restaurant)).toEqual({ minutes: '' })
    expect(legacyDuration(307)).toContain('5 мин 7 с')
    const maximum = legacyDuration(2147483647).replace(/[\u00A0\u202F]/g, ' ')
    expect(maximum).toContain('35 791 394 мин 7 с')
    const delivery = forms.delivery.parse(fields('delivery', restaurant))
    expect(changes(delivery, { ...delivery, delivery_fee: '250' })).toEqual({ delivery_fee: '250' })
  })
  it('tracks a map selection, a drag, reset and clearing as a pair', () => {
    const original = fields('info', restaurant)
    const point = locationFields({ lat: 55.7558123456789, lng: 37.6176 })
    const selected = draftValues(original, original, point)!
    expect(changes(forms.info.parse(original), forms.info.parse(selected))).toEqual({
      latitude: '55.7558123456789', longitude: '37.6176',
    })
    expect(draftValues(original, selected, locationFields(null))).toBeUndefined()
    const saved = { ...restaurant, ...point }
    const before = fields('info', saved)
    const moved = draftValues(before, before, locationFields({ lat: 1e-8, lng: 0 }))!
    expect(moved.latitude).toBe('0.00000001')
    expect(moved.longitude).toBe('0')
    expect(draftValues(before, moved, point)).toBeUndefined()
    expect(fields('info', saved)).toEqual(before)
    const cleared = draftValues(before, before, locationFields(null))!
    expect(changes(forms.info.parse(before), forms.info.parse(cleared))).toEqual({ latitude: null, longitude: null })
  })
  it('does not reserialize saved coordinates when changing another field', () => {
    const before = fields('info', { ...restaurant, latitude: '55.1234567890123456789', longitude: '0' })
    const edited = draftValues(before, before, { description: 'Строка 1\nСтрока 2' })!
    expect(changes(forms.info.parse(before), forms.info.parse(edited))).toEqual({ description: 'Строка 1\nСтрока 2' })
    expect(edited.latitude).toBe('55.1234567890123456789')
  })
  it('checks independent cart limits', () => {
    const valid = (max_cart_items: string, max_cart_units: string) =>
      forms.cart.safeParse({ max_cart_items, max_cart_units }).success
    expect(valid('500', '1')).toBe(true)
    expect(valid('1', '1000')).toBe(true)
    expect(valid('0', '1')).toBe(false)
    expect(valid('501', '1000')).toBe(false)
    expect(valid('1', '1001')).toBe(false)
    expect(valid('1.5', '10')).toBe(false)
  })
  it('patches only changed fields and detects a concurrent edit', () => {
    expect(changes({ name: 'A', phone: '+123' }, { name: 'A', phone: null })).toEqual({ phone: null })
    const body = flagPatch('accepting_orders', false)
    expect(body).toEqual({ accepting_orders: false })
    const update = { block: 'flags' as const, body, before: { ...restaurant.settings } }
    expect(() => checkConflict(update, restaurant)).not.toThrow()
    expect(() => checkConflict(update, {
      ...restaurant, settings: { ...restaurant.settings, accepting_orders: false },
    })).toThrow('изменились')
  })
  it('shares confirmed changes, preserving delivery and dine-in and invalidating the restaurant', async () => {
    const client = new QueryClient()
    client.setQueryData(restaurantKey, restaurant)
    await confirmed(client, { ...restaurant.settings, accepting_orders: false })
    expect(client.getQueryData(restaurantKey)).toMatchObject({
      settings: { accepting_orders: false, delivery_enabled: false, dine_in_enabled: true, delivery_fee: '200' },
    })
    expect(client.getQueryState(restaurantKey)?.isInvalidated).toBe(true)
    await confirmed(client, { ...restaurant, name: 'Новое имя' })
    expect(client.getQueryData(restaurantKey)).toMatchObject({ name: 'Новое имя' })
    client.clear()
  })
})

describe('password change', () => {
  const value = 'a'.repeat(15)
  const input = { current_password: 'x', new_password: value, confirmation: value }
  it('reports both password constraints on the corresponding form fields', async () => {
    const result = await zodResolver(passwordSchema)(
      { ...input, current_password: value, confirmation: 'b'.repeat(15) },
      undefined, { fields: {}, shouldUseNativeValidation: false },
    )
    expect(result.values).toEqual({})
    expect(result.errors).toMatchObject({
      new_password: { message: 'Выберите пароль, отличный от текущего.' },
      confirmation: { message: 'Пароли не совпадают.' },
    })
  })

  it('checks length, equality and confirmation without trimming', () => {
    expect(passwordSchema.safeParse(input).success).toBe(true)
    for (const change of [{ current_password: '' }, { current_password: value }, { confirmation: 'b'.repeat(15) },
      { new_password: 'a'.repeat(14), confirmation: 'a'.repeat(14) },
      { new_password: 'a'.repeat(129), confirmation: 'a'.repeat(129) }]) {
      expect(passwordSchema.safeParse({ ...input, ...change }).success).toBe(false)
    }
  })
  it('submits once without confirmation and ends the session only after success', async () => {
    const guard = exclusive()
    const finish = vi.fn()
    const send = vi.fn(async () => { expect(finish).not.toHaveBeenCalled() })
    const submit = () => replacePassword(input, send, finish)
    await Promise.all([guard(submit), guard(submit)])
    expect(send).toHaveBeenCalledTimes(1)
    expect(send).toHaveBeenCalledWith({ current_password: 'x', new_password: value })
    expect(finish).toHaveBeenCalledTimes(1)
  })
  it('keeps the session on wrong password', async () => {
    const finish = vi.fn()
    await expect(replacePassword(input, async () => {
      throw new ApiError(403, 'CURRENT_PASSWORD_INVALID')
    }, finish)).rejects.toThrow('Текущий пароль неверен')
    expect(finish).not.toHaveBeenCalled()
  })
})
