import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export const cn = (...args: ClassValue[]) => twMerge(clsx(args))
export const rubles = (value: string) => BigInt(value.replace(/\.0+$/, '')).toLocaleString('ru-RU') + ' ₽'
export const date = (value: string) => new Date(value).toLocaleString('ru-RU', {
  dateStyle: 'short', timeStyle: 'short',
})

export function exclusive() {
  let pending = false
  return async (submit: () => Promise<void>) => {
    if (pending) return
    pending = true
    try { await submit() } finally { pending = false }
  }
}
