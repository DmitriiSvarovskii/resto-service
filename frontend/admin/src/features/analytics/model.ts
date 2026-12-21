import { locale } from '@/i18n'
import { money } from '@/i18n/format'

import type { Order, Status } from '@/features/orders/types'

export const presets = {
  today: 'analytics.today', yesterday: 'analytics.yesterday', last_7_days: 'analytics.last7Days',
  last_30_days: 'analytics.last30Days', month_to_date: 'analytics.thisMonth', custom: 'analytics.customRange',
} as const
export type Range = { period: keyof typeof presets; date_from?: string; date_to?: string }
interface Snapshot { as_of: string; timezone: string; currency: string }
interface Amounts { completed_amount: string; delivery_amount: string; items_amount: string }
export interface Point extends Amounts {
  start_at: string; end_exclusive: string; created_count: number; amount_height_bp: number
}
export interface Period extends Snapshot {
  period: { date_from: string; date_to: string; granularity: 'hour' | 'day'; end_exclusive: string }
  next_local_midnight: string
  summary: Amounts & { created_count: number; completed_count: number; average_check: string | null }
  series: Point[]
  amount_ticks: { amount: string; height_bp: number }[]
  status_counts: Record<Status, number>
  fulfillment: Record<Order['fulfillment_type'], { count: number; percent: string | null }>
  top_products: {
    product_id: string; snapshot_name: string; current_name: string | null
    is_active: boolean | null; units: number; amount: string
  }[]
}
export type Recent = Pick<Order, 'id' | 'order_number' | 'created_at' | 'fulfillment_type' | 'total' | 'status'>
export interface Live extends Snapshot {
  active_count: number
  recent_orders: Recent[]
  stop_list: Record<'products' | 'modifiers', { count: number; items: { id: string; name: string }[] }>
}

// Check the wire value before formatting a report with the fixed INR symbol.
export function inRupees<T extends Snapshot>(data: T): T {
  if (data.currency !== 'INR') throw new Error('errors.unknown')
  return data
}

export function average(value: string | null) {
  if (value === null) return '—'
  // The API retains the exact two-decimal average. Round only its display.
  const [whole, fraction = ''] = value.split('.')
  return money((BigInt(whole) + (fraction.charAt(0) >= '5' ? 1n : 0n)).toString())
}

export function local(iso: string, zone: string, format: Intl.DateTimeFormatOptions) {
  try {
    return new Date(iso).toLocaleString(locale(), { ...format, timeZone: zone })
  } catch {
    return new Date(iso).toISOString()
  }
}

export function validRange(from: string, to: string) {
  const days = (Date.parse(to) - Date.parse(from)) / 86400000
  return days >= 0 && days < 92
}

export const liveOptions = {
  queryKey: ['analytics', 'live'], refetchInterval: 15000,
  refetchIntervalInBackground: false, refetchOnWindowFocus: 'always',
} as const
export const periodKey = (range: Range, zone?: string) => ['analytics', 'period', range, zone]
export function midnightDelay(midnight: string) {
  return Math.max(1000, Date.parse(midnight) - Date.now() + 500)
}

export function interval(data?: Period) {
  return data && Date.parse(data.period.end_exclusive) === Date.parse(data.as_of) ? 300000 : false
}
