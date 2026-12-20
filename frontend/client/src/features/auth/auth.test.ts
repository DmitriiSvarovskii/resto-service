import { afterEach, expect, it, vi } from 'vitest'
import { allowLocalLogin } from './local'
import { http, session } from '../../api/client'
import { backButton, telegram } from './telegram'

const original = http.defaults.adapter
afterEach(() => {
  http.defaults.adapter = original
  vi.unstubAllGlobals()
})

function server(failures: number, expired = false) {
  let logins = 0
  let profiles = 0
  const headers: unknown[] = []
  const bodies: string[] = []
  http.defaults.adapter = async config => {
    const login = config.url === '/auth/telegram'
    if (login) {
      logins++
      bodies.push(config.data)
    } else {
      profiles++
      headers.push(config.headers.get('Authorization'))
    }
    if (login ? expired : profiles <= failures) {
      throw { isAxiosError: true, response: { status: 401 } }
    }
    return {
      config, headers: {}, status: 200, statusText: 'OK',
      data: login ? { access_token: 'test-' + logins } : { id: 'guest' },
    }
  }
  return { headers, bodies, counts: () => [logins, profiles] }
}

it('keeps browser mode public without Telegram launch data', async () => {
  const api = server(0)
  expect(telegram()).toBeUndefined()
  expect(backButton(() => {})).toBeUndefined()
  await expect(session(() => undefined).profile()).rejects.toMatchObject({ status: 401 })
  expect(api.counts()).toEqual([0, 0])
})

it('shares authorization, keeps signed input intact and retries parallel 401 once', async () => {
  const api = server(2)
  const raw = 'user=a%2Bb&auth_date=1'
  const client = session(() => raw)
  const result = await Promise.all([client.profile(), client.profile()])
  expect(result).toEqual([{ id: 'guest' }, { id: 'guest' }])
  expect(api.counts()).toEqual([2, 4])
  expect(api.bodies.map(body => JSON.parse(body))).toEqual([{ initData: raw }, { initData: raw }])
  expect(api.headers).toEqual(['Bearer test-1', 'Bearer test-1', 'Bearer test-2', 'Bearer test-2'])
})

it('stops after the second denied profile request', async () => {
  const api = server(10)
  const client = session(() => 'signed')
  await expect(client.profile()).rejects.toMatchObject({ status: 401 })
  await expect(client.profile()).rejects.toMatchObject({ status: 401 })
  expect(api.counts()).toEqual([2, 2])
})

it('does not resubmit expired Telegram data', async () => {
  const api = server(0, true)
  const client = session(() => 'expired')
  await expect(client.profile()).rejects.toThrow('Telegram')
  await expect(client.profile()).rejects.toThrow('Telegram')
  expect(api.counts()).toEqual([1, 0])
})

it('releases the native back handler after dismissing a sheet', () => {
  const button = { show: vi.fn(), hide: vi.fn(), onClick: vi.fn(), offClick: vi.fn() }
  vi.stubGlobal('window', { Telegram: { WebApp: {
    initData: 'signed', BackButton: button, isVersionAtLeast: () => true,
  } } })
  const close = vi.fn()
  const release = backButton(close)
  expect(button.onClick).toHaveBeenCalledWith(close)
  release?.()
  expect(button.offClick).toHaveBeenCalledWith(close)
  expect(button.hide).toHaveBeenCalledOnce()
})

it('never enables the helper for builds, production or the default dev server', () => {
  expect(allowLocalLogin('build', 'localtest', false)).toBe(false)
  expect(allowLocalLogin('serve', 'localtest', true)).toBe(false)
  expect(allowLocalLogin('serve', 'development', false)).toBe(false)
  expect(allowLocalLogin('serve', 'localtest', false)).toBe(true)
})
