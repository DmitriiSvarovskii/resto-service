import { RequestError } from '../../api/client'
import { currentLanguage, type Key } from '../../i18n'
import { telegram } from '../auth/telegram'
import type { Order, Status } from './model'

export interface StaffOrder extends Order {
  customer_name: string
  delivery_latitude: string | null
  delivery_longitude: string | null
  allowed_transitions: Status[]
}

export interface Detail {
  order: StaffOrder
  timezone: string
  history: {
    new_status: Status
    created_at: string
    comment: string | null
    source: 'ADMIN' | 'CUSTOMER' | 'SYSTEM'
    actor_name: string | null
  }[]
}

async function request<T>(path: string, method: 'GET' | 'POST' | 'PATCH', token?: string,
  body?: object, signal?: AbortSignal): Promise<T> {
  const controller = new AbortController()
  const abort = () => controller.abort()
  const timer = window.setTimeout(abort, 15000)
  signal?.addEventListener('abort', abort, { once: true })
  if (signal?.aborted) abort()
  try {
    const response = await fetch('/api/v1/staff/' + path, {
      method, signal: controller.signal, credentials: 'omit', cache: 'no-store', redirect: 'error',
      headers: {
        'Accept-Language': currentLanguage(),
        ...(token && { Authorization: 'Bearer ' + token }),
        ...(body && { 'Content-Type': 'application/json' }),
      },
      body: body && JSON.stringify(body),
    })
    if (!response.ok) throw new RequestError(response.status)
    return await response.json()
  } finally {
    window.clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

export function staffClient() {
  let token: string | undefined
  return {
    async read(signal: AbortSignal) {
      if (!token) {
        const initData = telegram()?.initData
        if (!initData) throw new RequestError(403)
        const session = await request<{ access_token: string }>('session', 'POST', undefined, { initData }, signal)
        if (!session.access_token) throw new RequestError(403)
        token = session.access_token
      }
      return request<Detail>('order', 'GET', token, undefined, signal)
    },
    change(expected: Status, status: Status, reason: string) {
      return request<Detail>('order/status', 'PATCH', token, {
        expected_status: expected, status, ...(status === 'CANCELLED' && { reason }),
      })
    },
    refused(error: unknown) {
      return error instanceof RequestError && [401, 403, 404].includes(error.status)
    },
    problem(error: unknown): Key {
      if (error instanceof RequestError) {
        if (error.status === 401) return 'staff.expired'
        if (error.status === 403 || error.status === 404) return 'staff.denied'
        if (error.status === 409) return 'staff.changed'
        if (error.status === 422) return 'staff.invalid'
      }
      return 'staff.unknown'
    },
  }
}
