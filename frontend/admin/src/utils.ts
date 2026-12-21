import { locale } from '@/i18n'
import { money } from '@/i18n/format'
import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export const cn = (...args: ClassValue[]) => twMerge(clsx(args))
export { money as rupees, money as rubles }
export const date = (value: string, timeZone: string | undefined) => {
  const formatted = new Date(value).toLocaleString(locale(), {
    dateStyle: 'short', timeStyle: 'short', timeZone: timeZone ?? 'UTC',
  })
  return timeZone ? formatted : formatted + ' UTC'
}

export function exclusive() {
  let pending = false
  return async (submit: () => Promise<void>) => {
    if (pending) return
    pending = true
    try { await submit() } finally { pending = false }
  }
}
