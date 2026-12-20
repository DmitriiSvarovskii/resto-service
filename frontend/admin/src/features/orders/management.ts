import type { QueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/http'
import type { Status } from './types'

export const polling = {
  refetchInterval: 15000,
  refetchIntervalInBackground: false,
  refetchOnWindowFocus: 'always',
  staleTime: 0,
} as const

export function listOptions(page: number, recent: boolean, status: string, method: string, number: string) {
  const params = {
    page, page_size: recent ? 5 : 20, status: status === 'active' ? undefined : status || undefined,
    active_only: status === 'active' || undefined,
    fulfillment_type: method || undefined, order_number: number || undefined,
  }
  return { ...polling, queryKey: ['orders', params] as const }
}

const labels: Partial<Record<Status, string>> = {
  CONFIRMED: 'Подтвердить заказ', PREPARING: 'Начать приготовление',
  READY: 'Отметить готовым', OUT_FOR_DELIVERY: 'Передать в доставку',
  COMPLETED: 'Завершить заказ', REJECTED: 'Отклонить заказ',
}

export function actions(allowed: Status[]) {
  return allowed.flatMap(status => {
    const label = labels[status]
    return label ? [{ status, label }] : []
  })
}

export function statusRequest(id: string, status: Status, input = '') {
  const reason = input.trim()
  if (status === 'REJECTED') {
    if (!reason) throw new Error('Укажите причину отклонения.')
    if (Array.from(reason).length > 500 || /[\uD800-\uDFFF]/u.test(reason) || reason.includes(String.fromCharCode(0))) {
      throw new Error('Укажите корректный текст длиной до 500 символов.')
    }
  }
  return { path: '/orders/' + id + '/status', body: status === 'REJECTED' ? { status, reason } : { status } }
}

export function failure(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'Заказ уже изменён. Проверьте актуальный статус.'
    if (error.status === 401) return 'Сессия изменилась. Проверьте заказ перед повторным действием.'
    if (error.code === 'DATABASE_BUSY' || error.code === 'AUTH_BUSY') return error.message
    if (!error.status || error.status >= 500) return 'Результат операции неизвестен. Сверьте статус и историю.'
  }
  return error instanceof Error ? error.message : 'Не удалось обновить заказ.'
}

export function refreshOrder(client: QueryClient, id: string) {
  return Promise.all([['analytics'], ['orders'], ['order', id], ['history', id]].map(queryKey =>
    client.invalidateQueries({ queryKey })))
}

export { exclusive } from '@/utils'
