import i18n, { msg, apiKey } from '@/i18n'
import axios from 'axios'

export class ApiError extends Error {
  readonly uncertain: boolean
  constructor(readonly status: number, readonly code: string, retry?: number, writing = false) {
    const uncertain = writing && (!status || status === 408 || status >= 500) &&
      !['DATABASE_BUSY', 'AUTH_BUSY'].includes(code)
    const key = uncertain ? 'errors.uncertain' : apiKey(code, status)
    super(retry && Number.isSafeInteger(retry) && retry > 0
      ? msg('errors.retry', { reason: key, seconds: retry }) : key)
    this.uncertain = uncertain
  }
}

export const http = axios.create({ baseURL: '/api/v1/admin', withCredentials: true, timeout: 15000 })
http.interceptors.request.use(config => {
  config.headers.set('Accept-Language', i18n.language)
  return config
})
http.interceptors.response.use(response => response, (error: unknown) => {
  if (!axios.isAxiosError(error)) throw new ApiError(0, 'NETWORK')
  const { response, config } = error
  const code = response?.data?.error?.code
  if (config?.url === '/product-photos' && ![401, 403].includes(response?.status ?? 0)) {
    throw new ApiError(response?.status ?? 0, response?.status === 413 ? 'PHOTO_SIZE'
      : typeof code === 'string' ? code : 'PHOTO_FAILED')
  }
  const timeout = error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT'
  throw new ApiError(response?.status ?? 0, typeof code === 'string' ? code : timeout ? 'TIMEOUT' : 'NETWORK',
    Number(response?.headers['retry-after']), ['post', 'patch', 'put'].includes(config?.method ?? ''))
})

export function csrf(cookies: string) {
  const parts = cookies.split(';').map(part => part.trim())
  for (const name of ['__Host-resto_admin_csrf=', 'resto_admin_csrf_dev=']) {
    const value = parts.find(part => part.startsWith(name))?.slice(name.length)
    if (value) return value
  }
}

export async function csrfHeaders(force = false) {
  if (force || !csrf(document.cookie)) await http.get('/auth/csrf')
  const token = csrf(document.cookie)
  if (!token) throw new ApiError(403, 'CSRF_FAILED')
  return { 'X-CSRF-Token': token }
}

export async function postAuth<T>(action: 'login' | 'refresh', body?: unknown) {
  return (await http.post<T>('/auth/' + action, body, {
    headers: await csrfHeaders(action === 'login'),
  })).data
}
