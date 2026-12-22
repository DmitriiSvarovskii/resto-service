import { changed } from '@/features/content/conflict'
import { tr, num, type Choice } from '@/i18n'
import { bindLanguage } from '@/i18n/preferences'
import { QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { ApiError, csrfHeaders, http, postAuth } from '@/api/http'
import type { PasswordForm } from '@/features/settings/password'
import { replacePassword } from '@/features/settings/replacePassword'
import { expired, fence, restore, singleFlight } from './rotation'

interface Session {
  paused?: boolean
  user: { id: string; login: string; first_name: string; last_name: string | null; role: 'ADMIN'; admin_language_code?: Choice }
  access_expires_at: string
  session_expires_at: string
}

export const queries = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 15000 } } })
type State = Session | null | undefined | Error
let current: State
export let passwordChanged = false
const listeners = new Set<() => void>()
function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
export const useSession = () => useSyncExternalStore(subscribe, sessionSnapshot)
export function sessionSnapshot() { return current }

export class LogoutPending extends Error {
  constructor() { super('auth.signOutWasNotConfirmedBy') }
}

function session() { return current instanceof Error ? undefined : current }
const invalid = () => new ApiError(401, 'ADMIN_SESSION_INVALID')
const denied = (error: unknown) => error instanceof ApiError &&
  (error.status === 401 || error.code === 'ADMIN_REQUIRED')
const me = async () => (await http.get<Session>('/auth/me')).data

let timer: number
let generation = 0
export const catalogSessionKey = () => generation
function publish(next: State, reset = false, signedIn = false) {
  window.clearTimeout(timer)
  const previous = session()?.user.id
  current = next
  const active = session()
  if (reset || !active || active.user.id !== previous) {
    generation++
    queries.clear()
  }
  if (active && !active.paused) {
    passwordChanged = false
    const delay = Date.parse(active.access_expires_at) - Date.now() + 1200
    timer = window.setTimeout(sync, Math.max(5000, Math.min(delay, 900000)))
  }
  if (!active?.paused) bindLanguage(active?.user, saveLanguage, signedIn)
  listeners.forEach(listener => listener())
}

const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('resto:auth') : null
// Only a non-secret browser event marker. It never grants access.
const eventKey = 'resto:auth-event'
let marker = ''
let storageFailed = false
function storage() {
  if (storageFailed) return
  try { return window.localStorage } catch { storageFailed = true }
}
function sharedMarker() {
  try {
    const store = storage()
    return store ? store.getItem(eventKey) ?? '' : marker
  } catch {
    storageFailed = true
    return marker
  }
}
function announce(value: string) {
  marker = value
  try { storage()?.setItem(eventKey, value) } catch { storageFailed = true }
  channel?.postMessage(value)
}

let queue = Promise.resolve()
const sharedWrites = new Set<Promise<void>>()

function lock<T>(work: () => Promise<T>, shared = false): Promise<T> {
  if (navigator.locks) return shared
    ? navigator.locks.request('resto:auth', { mode: 'shared' }, work)
    : navigator.locks.request('resto:auth', work)
  // Without Web Locks keep the same reader/exclusive ordering within this tab.
  if (shared) {
    const result = queue.then(work)
    const done = result.then(() => undefined, () => undefined)
    sharedWrites.add(done)
    void done.then(() => sharedWrites.delete(done))
    return result
  }
  const result = Promise.all([queue, ...sharedWrites]).then(work)
  queue = result.then(() => undefined, () => undefined)
  return result
}

function applyMarker(value: string) {
  marker = value
  passwordChanged = value === 'password-changed'
  if (value === 'pending') publish(new LogoutPending())
  else if (value === 'out' || passwordChanged) publish(null)
  else publish(undefined)
}

function stillCurrent(start: number) {
  return start === generation && marker === sharedMarker()
}

function check(start: number) {
  if (marker !== sharedMarker()) void sync()
  if (!stillCurrent(start) || !session() || session()?.paused) throw invalid()
}

// Bind multi-step edits to the generation that opened the operation.
export function guardSession() {
  const start = generation
  return () => check(start)
}

async function verify(start: number) {
  try {
    return await lock(async () => {
      if (!stillCurrent(start)) return null
      const store = storage()
      const result = navigator.locks && store
        ? await restore(me, () => {
          if (!stillCurrent(start)) throw invalid()
          return postAuth<Session>('refresh')
        }, store)
        : await me()
      if (!stillCurrent(start)) return null
      publish(result)
      return result
    })
  } catch (error) {
    if (!stillCurrent(start)) return null
    const previous = session()
    if (denied(error)) publish(null)
    else if (previous) publish({ ...previous, paused: true })
    else publish(new Error('auth.couldNotVerifyYourSession'))
    return null
  }
}

let checking: { generation: number; run: () => Promise<Session | null> } | undefined
export function sync(): Promise<Session | null> {
  const value = sharedMarker()
  if (value !== marker) applyMarker(value)
  if (marker === 'pending' || marker === 'out' || marker === 'password-changed') {
    return Promise.resolve(null)
  }
  const start = generation
  if (checking?.generation !== start) {
    checking = { generation: start, run: singleFlight(() => verify(start)) }
  }
  return checking.run()
}

let loginPending = false
let loginUncertain = false
export async function login(credentials: { login: string; password: string }) {
  if (loginPending) throw invalid()
  loginPending = true
  const start = generation
  try {
    await lock(async () => {
      if (!stillCurrent(start) || current !== null) throw invalid()
      if (loginUncertain) {
        try {
          const actual = await me()
          if (!stillCurrent(start)) throw invalid()
          if (actual.user.login.toLowerCase() !== credentials.login.toLowerCase()) {
            loginUncertain = false
            throw new ApiError(409, 'LOGIN_CHANGED')
          }
          loginUncertain = false
          try { storage()?.removeItem(fence) } catch { /* storage unavailable */ }
          announce('login:' + crypto.randomUUID())
          publish(actual, true, true)
          return
        } catch (error) {
          if (!denied(error) || !stillCurrent(start)) throw error
          loginUncertain = false
        }
      }
      const result = await postAuth<Session>('login', credentials).catch((error: unknown) => {
        if (error instanceof ApiError && error.uncertain) loginUncertain = true
        throw error
      })
      if (!stillCurrent(start)) throw invalid()
      try { storage()?.removeItem(fence) } catch { /* storage unavailable */ }
      announce('login:' + crypto.randomUUID())
      publish(result, true, true)
    })
  } finally { loginPending = false }
}

export const logout = singleFlight(async () => {
  if (marker !== sharedMarker()) { await sync(); return }
  if (!session() && marker !== 'pending') return
  // Hide locally even while a refresh or another write still owns the lock.
  announce('pending')
  publish(undefined)
  const start = generation
  try {
    await lock(async () => {
      if (!stillCurrent(start)) return
      const headers = await csrfHeaders(true)
      if (!stillCurrent(start)) return
      const response = await http.post('/auth/logout', undefined, { headers })
      if (response.status !== 204) throw invalid()
      if (!stillCurrent(start)) return
      announce('out')
      publish(null)
    })
  } catch {
    if (stillCurrent(start)) publish(new LogoutPending())
  }
  if (marker !== sharedMarker()) await sync()
})

if (channel) channel.onmessage = event => {
  if (!storage() && typeof event.data === 'string' && event.data !== marker) {
    applyMarker(event.data)
    void sync()
  } else if (sharedMarker() !== marker) void sync()
}
window.addEventListener('storage', event => {
  if (event.key === eventKey && sharedMarker() !== marker) void sync()
})
window.addEventListener('focus', () => { if (session() || sharedMarker() !== marker) void sync() })
window.addEventListener('pageshow', event => {
  if (!event.persisted) return
  const previous = session()
  if (previous) publish({ ...previous, paused: true })
  void sync()
})

export async function get<T>(path: string, signal: AbortSignal, params?: object): Promise<T> {
  const start = generation
  const request = async () => {
    check(start)
    const result = await http.get<T>(path, { signal, params })
    check(start)
    if (signal.aborted) throw invalid()
    return result.data
  }
  try {
    return await request()
  } catch (error) {
    if (signal.aborted || !denied(error) || !stillCurrent(start) || session()?.paused) throw error
    const restored = await sync()
    if (!expired(error) || !restored || !stillCurrent(start) || signal.aborted) throw error
    try {
      return await request()
    } catch (retryError) {
      if (denied(retryError) && stillCurrent(start) && !signal.aborted) publish(null)
      throw retryError
    }
  }
}

// Only the two conditional catalog routes verify the expected cookie owner on the server.
export async function patchCatalogFlag<T>(
  path: string, expected_updated_at: string, expected_value: boolean, value: boolean,
): Promise<T> {
  const start = generation
  const owner = session()?.user.id
  try {
    return await lock(async () => {
      check(start)
      if (!owner || !expected_updated_at) throw invalid()
      const headers = await csrfHeaders()
      check(start)
      const response = await http.patch<T>(path, {
        expected_user_id: owner, expected_updated_at, expected_value, value,
      }, { headers })
      check(start)
      return response.data
    }, true)
  } catch (error) {
    if (stillCurrent(start) && (denied(error) || error instanceof ApiError && error.code === 'CSRF_FAILED')) {
      await sync()
    }
    throw error
  }
}

// Re-read the cookie owner inside the lock. Never replay a mutation.
async function authorized<T>(send: (headers: Record<string, string>) => Promise<T>,
  verifyWrite?: () => Promise<void>, pauseOnFailure = true) {
  const start = generation
  const owner = session()?.user.id
  try {
    return await lock(async () => {
      check(start)
      const actual = await me().catch((error: unknown) => {
        const previous = session()
        if (pauseOnFailure && previous && stillCurrent(start) && !denied(error)) publish({ ...previous, paused: true })
        throw error
      })
      check(start)
      if (actual.user.id !== owner) {
        publish(actual, true)
        throw invalid()
      }
      if (verifyWrite) {
        await verifyWrite()
        check(start)
      }
      const headers = await csrfHeaders()
      check(start)
      const result = await send(headers)
      check(start)
      return result
    })
  } catch (error) {
    if (denied(error) && stillCurrent(start) && !session()?.paused) await sync()
    throw error
  }
}

// Diagnostics have no create/reconciliation semantics and must never be replayed.
export function broadcastAction(id: string, revision: number, requestId?: string) {
  return authorized(async headers => {
    if (requestId) {
      await http.post('/broadcasts/' + id + '/send', { revision, request_id: requestId }, { headers })
    } else {
      await http.delete('/broadcasts/' + id, { params: { revision }, headers })
    }
  })
}

export function notificationAction(action: 'check' | 'test', body: object) {
  return authorized(async headers => {
    await http.post('/notifications/' + action, body, { headers })
  })
}

async function saveLanguage(language_code: Choice) {
  await authorized(async headers => {
    const { data } = await http.patch<Session>('/auth/me/language', { language_code }, { headers })
    if (data.user.id !== session()?.user.id || data.user.admin_language_code !== language_code) {
      throw invalid()
    }
  }, undefined, false)
}

export async function changePassword(values: PasswordForm) {
  const start = generation
  await replacePassword(values, async body => {
    await authorized(async headers => {
      const result = await http.post('/auth/change-password', body, { headers }).catch((error: unknown) => {
        if (error instanceof ApiError && error.uncertain && stillCurrent(start)) void sync()
        throw error
      })
      if (result.status !== 204) throw invalid()
    })
  }, () => {
    if (!stillCurrent(start)) return
    announce('password-changed')
    passwordChanged = true
    publish(null)
  })
}

export function patch<T>(path: string, body: object, before?: object) {
  return write<T>('patch', path, body, before)
}

export function write<T>(method: 'post' | 'patch' | 'put', path: string, body: object, before?: object, photo?: File) {
  const start = generation
  const key = ['uncertain-create', path]
  async function verifyWrite() {
    if (before) {
      const latest = (await http.get<Record<string, unknown>>(path)).data
      if (changed(before, latest, body)) {
        throw new ApiError(409, 'EDIT_CONFLICT')
      }
    }
    const previous = method === 'post' && queries.getQueryData<string>(key)
    if (previous) {
      const params = path === '/products' ? { search: previous } : undefined
      const { data } = await http.get<{ name: string }[] | { total: number }>(path, { params })
      check(start)
      const count = Array.isArray(data) ? data.filter(row => row.name === previous).length : data.total
      if (!window.confirm(tr('catalog.repeat', { name: previous, total: num(count) }))) {
        throw new ApiError(409, 'CREATE_CANCELLED')
      }
    }
  }
  return authorized(async headers => {
    let data = body
    if (photo) {
      const upload = await http.post<{ photo_token: string }>('/product-photos', photo, {
        headers: { ...headers, 'Content-Type': 'application/octet-stream' }, timeout: 120000,
      })
      check(start)
      if (!upload.data?.photo_token) throw new ApiError(422, 'PHOTO_INVALID')
      if (before) {
        await verifyWrite()
        check(start)
      }
      data = { ...body, photo_token: upload.data.photo_token }
      Reflect.deleteProperty(data, 'image_url')
    }
    try {
      const result = await http.request<T>({ method, url: path, data, headers })
      if (method === 'post' && stillCurrent(start)) queries.removeQueries({ queryKey: key })
      return result.data
    } catch (error) {
      if (method === 'post' && stillCurrent(start) && error instanceof ApiError && error.uncertain) {
        queries.setQueryDefaults(key, { gcTime: Infinity })
        queries.setQueryData(key, String(Reflect.get(body, 'name')))
      }
      throw error
    }
  }, before || method === 'post' ? verifyWrite : undefined)
}
