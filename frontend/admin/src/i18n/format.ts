import { locale } from './index'

// The API supplies exact decimal strings. Keep the integer part in BigInt.
export function money(value: string) {
  const [whole, fraction = ''] = value.split('.')
  if (!/^0*$/.test(fraction)) throw new RangeError('Expected whole INR amount')
  const format = new Intl.NumberFormat(locale(), {
    style: 'currency', currency: 'INR', currencyDisplay: 'narrowSymbol',
    minimumFractionDigits: 0, maximumFractionDigits: 0,
  })
  return format.formatToParts(BigInt(whole))
    .map(part => part.type === 'currency' ? '₹' : part.value).join('')
}

export function duration(seconds: number) {
  const unit = (value: number, unit: string) =>
    new Intl.NumberFormat(locale(), { style: 'unit', unit, unitDisplay: 'short' }).format(value)
  return [unit(Math.floor(seconds / 60), 'minute'), unit(seconds % 60, 'second')].join(' ')
}

export const grams = (weight: number) =>
  new Intl.NumberFormat(locale(), { style: 'unit', unit: 'gram' }).format(weight)

export function percent(value: string | null) {
  if (value === null) return '—'
  return new Intl.NumberFormat(locale(), { style: 'percent', maximumFractionDigits: 2 })
    .format(Number(value) / 100)
}

export const formatDay = (day: string) =>
  new Intl.DateTimeFormat(locale(), { timeZone: 'UTC', dateStyle: 'medium' })
    .format(new Date(day + 'T00:00:00Z'))
