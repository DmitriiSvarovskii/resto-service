import { tr, type Key } from '@/i18n'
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

const labels: Partial<Record<Status, Key>> = {
  CONFIRMED: 'orders.confirmOrder', PREPARING: 'orders.startPreparing',
  READY: 'orders.markAsReady', OUT_FOR_DELIVERY: 'orders.sendOutForDelivery',
  COMPLETED: 'orders.completeOrder', REJECTED: 'orders.rejectOrderLabel', CANCELLED: 'orders.cancelOrder',
}

export function actions(allowed: Status[]) {
  return allowed.flatMap(status => {
    const label = labels[status]
    return label ? [{ status, label: tr(label) }] : []
  })
}

export function statusRequest(id: string, status: Status, input = '') {
  const reason = input.trim()
  const needsReason = status === 'REJECTED' || status === 'CANCELLED'
  if (needsReason) {
    if (!reason) throw new Error(status === 'CANCELLED' ? 'errors.CANCELLATION_REASON_REQUIRED' : 'orders.enterAReasonForRejection')
    if (Array.from(reason).length > 500 || /[\uD800-\uDFFF]/u.test(reason) || reason.includes(String.fromCharCode(0))) {
      throw new Error('orders.enterValidTextUpTo500')
    }
  }
  return { path: '/orders/' + id + '/status', body: needsReason ? { status, reason } : { status } }
}

export function failure(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'orders.theOrderHasChangedCheckIts'
    if (error.status === 401) return 'orders.yourSessionChangedCheckTheOrder'
    if (error.code === 'DATABASE_BUSY' || error.code === 'AUTH_BUSY') return error.message
    if (!error.status || error.status >= 500) return 'orders.theOutcomeIsUnknownCheckThe'
  }
  return error instanceof Error ? error.message : 'orders.couldNotUpdateTheOrder'
}

export function refreshOrder(client: QueryClient, id: string) {
  return Promise.all([['analytics'], ['orders'], ['order', id], ['history', id]].map(queryKey =>
    client.invalidateQueries({ queryKey })))
}

export { exclusive } from '@/utils'
