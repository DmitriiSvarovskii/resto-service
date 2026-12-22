import { currentLanguage, tr, type Language } from '../i18n'
import axios from 'axios'

const http = axios.create({ baseURL: '/api/v1', timeout: 15000 })
http.interceptors.request.use(config => {
  if (!config.headers.has('Accept-Language')) config.headers.set('Accept-Language', currentLanguage())
  return config
})

export class RequestError extends Error {
  constructor(readonly status: number, readonly code?: string) {
    super(status === 401 || status === 403 || status === 422
      ? tr('auth.failed')
      : status >= 500 ? tr('common.unavailable') : tr('common.fetch'))
  }
}

http.interceptors.response.use(response => response, (error: unknown) => {
  if (!axios.isAxiosError(error)) throw new RequestError(0)
  throw new RequestError(error.response?.status ?? 0, error.response?.data?.error?.code)
})

export async function read<T>(path: string, signal?: AbortSignal, language = currentLanguage()): Promise<T> {
  return (await http.get<T>(path, { signal, headers: { 'Accept-Language': language } })).data
}

export interface Profile { client_language_code?: Language | null; id: string; first_name: string; phone?: string | null; is_active: boolean }

export function session(source: () => string | undefined | Promise<string>) {
  let token: string | undefined
  let pending: Promise<string> | undefined
  let generation = 0
  let rejected = false
  async function exchange() {
    const initData = await source()
    if (!initData) throw new RequestError(401)
    const response = await http.post<{ access_token: string }>('/auth/telegram', { initData })
    if (!response.data.access_token) throw new RequestError(401)
    token = response.data.access_token
    generation++
    return token
  }
  function authorize() {
    if (rejected) throw new RequestError(401)
    return pending ??= exchange().catch((error: unknown) => {
      if (error instanceof RequestError && [401, 403, 422].includes(error.status)) rejected = true
      throw error
    }).finally(() => { pending = undefined })
  }
  async function authorized<T>(method: 'get' | 'post' | 'patch' | 'delete', url: string,
    data?: object, signal?: AbortSignal, key?: string, language = currentLanguage(),
    cartVersion?: number): Promise<T> {
    for (let attempt = 0; attempt < 2; attempt++) {
      const current = token ?? await authorize()
      const version = generation
      try {
        return (await http.request<T>({ method, url, data, signal,
          params: cartVersion === undefined ? undefined : { expected_version: cartVersion },
          headers: { Authorization: 'Bearer ' + current, 'Idempotency-Key': key, 'Accept-Language': language },
        })).data
      } catch (error) {
        if (!(error instanceof RequestError) || error.status !== 401) throw error
        if (generation === version) {
          token = undefined
          if (attempt) rejected = true
        }
        if (method !== 'get' && url !== '/orders/preview') throw error
      }
    }
    throw new RequestError(401)
  }
  return { profile: () => authorized<Profile>('get', '/users/me'), authorized }
}

export { http }
