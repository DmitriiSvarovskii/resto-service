import { afterEach, beforeEach, expect, it, vi } from 'vitest'

class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, readonly uncertain = false) { super(code) }
}

const expired = new ApiError(401, 'ADMIN_ACCESS_EXPIRED')
const outage = new ApiError(503, 'UNAVAILABLE')
const profile = { user: { id: 'a' }, access_expires_at: new Date(Date.now() + 60000).toISOString() }
const get = vi.fn(async (path: string): Promise<{ data: unknown }> => ({
  data: path === '/auth/me' ? profile : 'orders',
}))
const post = vi.fn(async () => ({ status: 204 }))
const request = vi.fn(async () => ({ data: true }))
const postAuth = vi.fn(async (action: string) => {
  if (action !== 'login' && action !== 'refresh') throw Error(action)
  return profile
})
const csrfHeaders = vi.fn(async () => ({ 'X-CSRF-Token': 'test' }))
const values = new Map<string, string>()
const channels: Channel[] = []
class Channel {
  constructor() { channels.push(this) }
  onmessage?: (event: { data: string }) => void
  postMessage = vi.fn()
}

async function tab() {
  vi.resetModules()
  return import('./session')
}

beforeEach(() => {
  values.clear()
  channels.length = 0
  let tail = Promise.resolve()
  vi.stubGlobal('navigator', { locks: {
    request: (_name: string, work: () => Promise<unknown>) => {
      const result = tail.then(work)
      tail = result.then(() => undefined, () => undefined)
      return result
    },
  } })
  vi.stubGlobal('BroadcastChannel', Channel)
  vi.stubGlobal('window', Object.assign(new EventTarget(), {
    localStorage: {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    },
    setTimeout: vi.fn(), clearTimeout: vi.fn(),
  }))
  vi.doMock('@/api/http', () => ({ ApiError, csrfHeaders, postAuth, http: { get, post, request } }))
})

afterEach(() => {
  vi.doUnmock('@/api/http')
  vi.unstubAllGlobals()
  vi.resetAllMocks()
  vi.resetModules()
})

const signal = () => new AbortController().signal

it('serializes tabs, shares a rotation and retries each read just once', async () => {
  const first = await tab()
  const second = await tab()
  await Promise.all([first.sync(), second.sync()])
  let valid = false
  get.mockImplementation(async path => {
    if (!valid) throw expired
    return { data: path === '/auth/me' ? profile : 'orders' }
  })
  postAuth.mockImplementationOnce(async () => { valid = true; return profile })
  const results = await Promise.all([first, first, second].map(t => t.get('/orders', signal())))
  expect(results).toEqual(['orders', 'orders', 'orders'])
  expect(postAuth).toHaveBeenCalledExactlyOnceWith('refresh')
  expect(get.mock.calls.filter(([path]) => path === '/orders')).toHaveLength(6)
})

it('does not rotate again after losing a refresh response and reloading', async () => {
  const first = await tab()
  await first.sync()
  get.mockRejectedValue(expired)
  postAuth.mockRejectedValueOnce(outage)
  await first.sync()
  expect(first.sessionSnapshot()).toMatchObject({ paused: true })
  const next = await tab()
  await next.sync()
  expect(next.sessionSnapshot()).toBeNull()
  expect(postAuth).toHaveBeenCalledTimes(1)
})

it('requires explicit login without Web Locks and ignores duplicate login', async () => {
  vi.stubGlobal('navigator', {})
  const t = await tab()
  get.mockRejectedValueOnce(expired)
  await t.sync()
  expect(postAuth).not.toHaveBeenCalled()
  const input = { login: 'example', password: 'test' }
  const results = await Promise.allSettled([t.login(input), t.login(input)])
  expect(results.map(r => r.status)).toEqual(['fulfilled', 'rejected'])
  expect(postAuth).toHaveBeenCalledExactlyOnceWith('login', input)
})

it.each([0, 401, 403, 503, 200])('requires explicit logout retry after status %i', async status => {
  const t = await tab()
  await t.sync()
  t.queries.setQueryData(['orders'], true)
  if (status === 200) post.mockResolvedValueOnce({ status })
  else post.mockRejectedValueOnce(new ApiError(status, 'FAILED'))
  await Promise.all([t.logout(), t.logout()])
  expect(t.sessionSnapshot()).toBeInstanceOf(t.LogoutPending)
  expect(t.queries.getQueryData(['orders'])).toBeUndefined()
  expect(post).toHaveBeenCalledTimes(1)
  const next = await tab()
  await next.sync()
  expect(next.sessionSnapshot()).toBeInstanceOf(next.LogoutPending)
  expect(get).toHaveBeenCalledTimes(1)
  expect(postAuth).not.toHaveBeenCalled()
  await next.logout()
  expect(csrfHeaders).toHaveBeenLastCalledWith(true)
  expect(post).toHaveBeenCalledTimes(2)
  expect(next.sessionSnapshot()).toBeNull()
  await next.sync()
  expect(get).toHaveBeenCalledTimes(1)
})

it('hides data immediately and waits for rotation before logout', async () => {
  const t = await tab()
  await t.sync()
  let finish!: () => void
  const gate = new Promise<void>(resolve => { finish = resolve })
  get.mockRejectedValueOnce(expired)
  postAuth.mockImplementationOnce(async () => { await gate; return profile })
  const pending = t.sync()
  await vi.waitFor(() => expect(postAuth).toHaveBeenCalledTimes(1))
  const exit = t.logout()
  expect(t.sessionSnapshot()).toBeUndefined()
  expect(post).not.toHaveBeenCalled()
  finish()
  await Promise.all([pending, exit])
  expect(post).toHaveBeenCalledTimes(1)
  expect(t.sessionSnapshot()).toBeNull()
})

it('rejects late reads even before the other tab receives the logout event', async () => {
  const a = await tab()
  const b = await tab()
  await Promise.all([a.sync(), b.sync()])
  let finish!: (value: { data: string }) => void
  get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  const late = b.get('/orders', signal())
  await a.logout()
  finish({ data: 'old' })
  await expect(late).rejects.toMatchObject({ status: 401 })
  channels[1].onmessage?.({ data: 'pending' })
  expect(b.sessionSnapshot()).toBeNull()
})

it('blocks paused writes, resumes only for the same owner and clears on replacement', async () => {
  const t = await tab()
  await t.sync()
  t.queries.setQueryData(['draft'], true)
  get.mockRejectedValueOnce(outage)
  await t.sync()
  expect(t.sessionSnapshot()).toMatchObject({ paused: true })
  await expect(t.patch('/settings', {})).rejects.toThrow()
  await t.sync()
  expect(t.sessionSnapshot()).toEqual(profile)
  expect(t.queries.getQueryData(['draft'])).toBe(true)
  get.mockResolvedValueOnce({ data: { ...profile, user: { id: 'b' } } })
  await expect(t.patch('/settings', {})).rejects.toThrow()
  expect(request).not.toHaveBeenCalled()
  expect(t.queries.getQueryData(['draft'])).toBeUndefined()
  expect(t.sessionSnapshot()).toMatchObject({ user: { id: 'b' } })
})

it('propagates password revocation through storage without BroadcastChannel', async () => {
  vi.stubGlobal('BroadcastChannel', undefined)
  const a = await tab()
  const b = await tab()
  await Promise.all([a.sync(), b.sync()])
  await a.changePassword({ current_password: 'a', new_password: 'b', confirmation: 'b' })
  window.dispatchEvent(Object.assign(new Event('storage'), { key: 'resto:auth-event' }))
  expect(b.sessionSnapshot()).toBeNull()
  expect(b.passwordChanged).toBe(true)
  expect(post).toHaveBeenCalledExactlyOnceWith('/auth/change-password',
    { current_password: 'a', new_password: 'b' }, { headers: { 'X-CSRF-Token': 'test' } })
})

it('reconciles simultaneous exits and clears both caches', async () => {
  const a = await tab()
  const b = await tab()
  await Promise.all([a.sync(), b.sync()])
  a.queries.setQueryData(['orders'], true)
  b.queries.setQueryData(['orders'], true)
  await Promise.all([a.logout(), b.logout()])
  channels[1].onmessage?.({ data: 'out' })
  expect(post).toHaveBeenCalledTimes(1)
  for (const t of [a, b]) {
    expect(t.sessionSnapshot()).toBeNull()
    expect(t.queries.getQueryData(['orders'])).toBeUndefined()
  }
})

it('stops after the second denied read and never replays a denied mutation', async () => {
  const t = await tab()
  await t.sync()
  request.mockRejectedValueOnce(expired)
  await expect(t.patch('/settings', {})).rejects.toBe(expired)
  expect(request).toHaveBeenCalledTimes(1)
  get.mockRejectedValue(expired)
  await expect(t.get('/orders', signal())).rejects.toBe(expired)
  expect(postAuth).toHaveBeenCalledExactlyOnceWith('refresh')
  expect(t.sessionSnapshot()).toBeNull()
})

it('drops cached data on confirmed revocation without refreshing', async () => {
  const t = await tab()
  await t.sync()
  t.queries.setQueryData(['orders'], true)
  get.mockRejectedValueOnce(new ApiError(401, 'ADMIN_SESSION_INVALID'))
  await t.sync()
  expect(t.sessionSnapshot()).toBeNull()
  expect(t.queries.getQueryData(['orders'])).toBeUndefined()
  expect(postAuth).not.toHaveBeenCalled()
})

it('does not queue a second login when the first credentials are refused', async () => {
  const t = await tab()
  get.mockRejectedValueOnce(new ApiError(401, 'ADMIN_SESSION_INVALID'))
  await t.sync()
  postAuth.mockRejectedValueOnce(new ApiError(401, 'INVALID_CREDENTIALS'))
  const input = { login: 'example', password: 'test' }
  const results = await Promise.allSettled([t.login(input), t.login(input)])
  expect(results.map(result => result.status)).toEqual(['rejected', 'rejected'])
  expect(postAuth).toHaveBeenCalledExactlyOnceWith('login', input)
})

it('checks cookies before a second login after a timeout', async () => {
  const t = await tab()
  get.mockRejectedValueOnce(new ApiError(401, 'ADMIN_SESSION_INVALID'))
  await t.sync()
  postAuth.mockRejectedValueOnce(new ApiError(0, 'TIMEOUT', true))
  const input = { login: 'example', password: 'test' }
  await expect(t.login(input)).rejects.toMatchObject({ uncertain: true })
  const actual = { ...profile, user: { id: 'a', login: 'Example' } }
  get.mockResolvedValueOnce({ data: actual })
  await t.login(input)
  expect(t.sessionSnapshot()).toEqual(actual)
  expect(postAuth).toHaveBeenCalledTimes(1)
})

it.each([
  { path: '/products/a', before: { price: '150' }, latest: { price: '180' } },
  { path: '/categories/a', before: { parent_id: null }, latest: { parent_id: 'b' } },
  { path: '/modifier-groups/a', before: { min_selections: 1 }, latest: { min_selections: 2 } },
  { path: '/modifiers/a', before: { is_available: true }, latest: { is_available: false } },
])('rejects a conflicting change to $path before PATCH', async ({ path, before, latest }) => {
  const t = await tab()
  await t.sync()
  get.mockResolvedValueOnce({ data: profile }).mockResolvedValueOnce({ data: latest })
  await expect(t.patch(path, latest, before)).rejects.toMatchObject({ code: 'EDIT_CONFLICT' })
  expect(request).not.toHaveBeenCalled()
})

it('preserves independent edits and sends only the changed money field', async () => {
  const t = await tab()
  await t.sync()
  const before = { name: 'first', price: '10' }
  get.mockResolvedValueOnce({ data: profile }).mockResolvedValueOnce({ data: { name: 'other', price: '10' } })
  await t.patch('/products/a', { price: '1000000' }, before)
  expect(request).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    method: 'patch', url: '/products/a', data: { price: '1000000' },
  }))
})

it('requires a successful list check and explicit consent after a lost create response', async () => {
  const t = await tab()
  await t.sync()
  const confirm = vi.fn(() => false)
  window.confirm = confirm
  const create = () => t.write('post', '/products', { name: 'Soup' })
  request.mockRejectedValueOnce(new ApiError(0, 'NETWORK', true))
  await expect(create()).rejects.toMatchObject({ uncertain: true })
  get.mockResolvedValueOnce({ data: profile }).mockRejectedValueOnce(outage)
  await expect(create()).rejects.toBe(outage)
  expect(confirm).not.toHaveBeenCalled()
  get.mockResolvedValueOnce({ data: profile }).mockResolvedValueOnce({ data: { total: 1 } })
  await expect(create()).rejects.toMatchObject({ code: 'CREATE_CANCELLED' })
  expect(confirm).toHaveBeenCalledTimes(1)
  expect(request).toHaveBeenCalledTimes(1)
  confirm.mockReturnValueOnce(true)
  get.mockResolvedValueOnce({ data: profile }).mockResolvedValueOnce({ data: { total: 0 } })
  await create()
  expect(request).toHaveBeenCalledTimes(2)
  expect(t.queries.getQueryData(['uncertain-create', '/products'])).toBeUndefined()
})

it('rejects a delayed continuation even after the same account signs back in', async () => {
  const t = await tab()
  await t.sync()
  const verify = t.guardSession()
  await t.logout()
  await t.login({ login: 'example', password: 'test' })
  expect(verify).toThrow()
  expect(request).not.toHaveBeenCalled()
})
