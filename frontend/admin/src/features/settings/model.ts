import { changed } from '@/features/content/conflict'
import type { Translations } from '@/features/content/model'
import { tr, msg } from '@/i18n'
import { duration } from '@/i18n/format'
import { ApiError } from '@/api/http'
import { z } from 'zod'
import type { QueryClient } from '@tanstack/react-query'
import { integer, text } from '@/features/catalog/model'

export interface Area {
  id: string | null
  name_ru: string
  name_en: string
  fee: string
  is_active: boolean
  sort_order: number
}
export interface Settings {
  delivery_pricing_mode: 'FIXED' | 'AREA'
  delivery_areas: Area[]
  working_hours: string[] | null
  average_delivery_time_minutes: number | null
  accepting_orders: boolean
  delivery_enabled: boolean
  dine_in_enabled: boolean
  delivery_fee: string
  minimum_delivery_order_amount: string
  cancellation_timeout_seconds: number
  max_cart_items: number
  max_cart_units: number
}
export interface Restaurant {
  timezone: string
  id: string
  translations?: Translations
  name: string
  description: string | null
  address: string | null
  phone: string | null
  latitude: string | null
  longitude: string | null
  currency: string
  is_active: boolean
  settings: Settings
}
export type Flag = 'accepting_orders' | 'delivery_enabled' | 'dine_in_enabled'
export type Block = 'hours' | 'info' | 'delivery' | 'cancellation' | 'cart'
export const restaurantKey = ['restaurant'] as const
export const flagPatch = (key: Flag, value: boolean) => ({ [key]: value })

function coordinate(max: number) {
  return z.string().trim().transform(value => value.replace(',', '.')).refine(value => {
    if (!value) return true
    if (!/^[+-]?[0-9]+(?:[.][0-9]+)?$/.test(value)) return false
    const [whole, fraction = ''] = value.replace(/^[+-]/, '').split('.')
    return BigInt(whole) < BigInt(max) || (BigInt(whole) === BigInt(max) && !/[1-9]/.test(fraction))
  }, msg('validation.coordinate', { max }))
}

const amount = (max: number) => z.string().refine(value => integer(value, 0, max),
  msg('validation.money', { max })).transform(value => BigInt(value).toString())
const count = (min: number, max: number) => z.string().refine(value => integer(value, min, max),
  msg('validation.number', { min, max })).transform(Number)
const optional = (max: number) => text(max).transform(value => value || null)
export const days = Array.from({ length: 7 }, (_, i) => 'day' + i)
const clock = /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/
export const forms = {
  hours: z.record(z.string(), z.string()).transform((values, ctx) => {
    const week = days.map(key => values[key] ?? '')
    if (week.every(value => !value)) return { working_hours: null }
    week.forEach((value, index) => {
      if (value === 'closed' || value === '24h') return
      const [start, end] = value.split('-')
      if (!clock.test(start) || !clock.test(end) || start === end) {
        ctx.addIssue({ code: 'custom', path: [days[index]], message: 'hours.invalid' })
      }
    })
    return { working_hours: week }
  }),
  info: z.object({
    timezone: z.string().min(1, 'validation.chooseATimeZone'),
    name: text(200).refine(Boolean, 'validation.enterAName'),
    description: optional(2000), address: optional(500),
    phone: text(40).refine(value => !value || (/^[+][0-9 ()-]+$/.test(value) && /[0-9]/.test(value)),
      'validation.enterAnInternationalPhoneNumberStarting').transform(value => value || null),
    latitude: coordinate(90).transform(value => value || null),
    longitude: coordinate(180).transform(value => value || null),
  }).refine(data => Boolean(data.latitude) === Boolean(data.longitude), {
    path: ['longitude'], message: 'validation.enterBothCoordinatesOrClearBoth',
  }),
  delivery: z.object({
    delivery_enabled: z.enum(['true', 'false']).transform(value => value === 'true').optional(),
    delivery_pricing_mode: z.enum(['FIXED', 'AREA']).optional(),
    average_delivery_time_minutes: z.string().refine(value => !value || integer(value, 1),
      msg('validation.number', { min: 1, max: 2147483647 })).transform(value => value ? Number(value) : null).optional(),
    delivery_fee: amount(100000), minimum_delivery_order_amount: amount(1000000),
  }),
  cancellation: z.object({
    minutes: count(0, Math.floor(2147483647 / 60)),
  }).transform(data => ({ cancellation_timeout_seconds: data.minutes * 60 })),
  cart: z.object({ max_cart_items: count(1, 500), max_cart_units: count(1, 1000) }),
}

export function fields(block: Block, restaurant: Restaurant): Record<string, string> {
  const settings = restaurant.settings
  switch (block) {
    case 'info': return {
      timezone: restaurant.timezone, name: restaurant.name, description: restaurant.description ?? '', address: restaurant.address ?? '',
      phone: restaurant.phone ?? '', latitude: decimal(restaurant.latitude), longitude: decimal(restaurant.longitude),
    }
    case 'hours': return Object.fromEntries(days.map((key, i) => [key, settings.working_hours?.[i] ?? '']))
    case 'delivery': return {
      delivery_enabled: String(settings.delivery_enabled),
      delivery_pricing_mode: settings.delivery_pricing_mode,
      average_delivery_time_minutes: String(settings.average_delivery_time_minutes ?? ''),
      delivery_fee: settings.delivery_fee, minimum_delivery_order_amount: settings.minimum_delivery_order_amount,
    }
    case 'cart': return { max_cart_items: String(settings.max_cart_items), max_cart_units: String(settings.max_cart_units) }
    case 'cancellation': return {
      minutes: settings.cancellation_timeout_seconds % 60 === 0
        ? String(settings.cancellation_timeout_seconds / 60) : '',
    }
  }
}

// Decimal can serialize very small coordinates using scientific notation.
function decimal(value: string | null) {
  if (!value) return ''
  const match = /^(-?)([0-9])(?:[.]([0-9]+))?[eE]-([0-9]+)$/.exec(value)
  if (!match) return value
  return match[1] + '0.' + '0'.repeat(Number(match[4]) - 1) + match[2] + (match[3] ?? '')
}

export type Body = Record<string, unknown>
export function changes(before: Body, after: Body): Body {
  return Object.fromEntries(Object.entries(after).filter(([key, value]) => before[key] !== value))
}

export type Update = { block: Block | 'flags'; body: Body; before: Body }

export function checkConflict(update: Update, latest: Restaurant) {
  const source: Body = update.block === 'info' ? { ...latest } : { ...latest.settings }
  if (changed(update.before, source, update.body)) {
    throw new ApiError(409, 'SETTINGS_CHANGED')
  }
}

export async function confirmed(client: QueryClient, result: Restaurant | Settings, verify?: () => void) {
  await client.cancelQueries({ queryKey: restaurantKey })
  verify?.()
  client.setQueriesData<Restaurant>({ queryKey: restaurantKey }, current =>
    !current ? current : 'settings' in result ? result : { ...current, settings: result })
  await Promise.all([restaurantKey, ['analytics']].map(queryKey => client.invalidateQueries({ queryKey })))
}

export function legacyDuration(seconds: number) {
  return seconds % 60 ? tr('settings.duration', { duration: duration(seconds) }) : ''
}

export function locationFields(point: { lat: number; lng: number } | null) {
  return point ? { latitude: decimal(String(point.lat)), longitude: decimal(String(point.lng)) }
    : { latitude: '', longitude: '' }
}

export function draftValues(original: Record<string, string>, values: Record<string, string>,
  edited: Record<string, string>) {
  const next = { ...values, ...edited }
  return Object.keys(changes(original, next)).length ? next : undefined
}
