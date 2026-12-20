import { describe, expect, it, vi } from 'vitest'
import { ApiError, csrf } from '@/api/http'
import { rubles } from '@/utils'
import { restore, singleFlight } from './rotation'

function storage() {
  const values = new Map<string, string>()
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => { values.set(key, value) },
    removeItem: (key: string) => { values.delete(key) },
  }
}

const expired = async (): Promise<string> => { throw new ApiError(401, 'ADMIN_ACCESS_EXPIRED') }

describe('session coordination', () => {
  it('shares one in-flight operation and releases it after completion', async () => {
    const rotate = vi.fn(async () => 'ok')
    const sync = singleFlight(rotate)
    await Promise.all([sync(), sync(), sync()])
    expect(rotate).toHaveBeenCalledTimes(1)
    await sync()
    expect(rotate).toHaveBeenCalledTimes(2)
  })

  it('checks me again when the next tab acquires the lock', async () => {
    const shared = storage()
    const rotate = vi.fn(async () => 'renewed')
    await restore(expired, rotate, shared)
    expect(await restore(async () => 'current', rotate, shared)).toBe('current')
    expect(rotate).toHaveBeenCalledTimes(1)
  })

  it('never retries an uncertain rotation after reload', async () => {
    const shared = storage()
    const rotate = vi.fn(async () => { throw new Error('timeout') })
    await expect(restore(expired, rotate, shared)).rejects.toThrow('timeout')
    await expect(restore(expired, rotate, shared)).rejects.toMatchObject({ status: 401 })
    expect(rotate).toHaveBeenCalledTimes(1)
  })

  it.each([403, 429, 503])('does not rotate on %i', async status => {
    const rotate = vi.fn(async () => 'unexpected')
    await expect(restore(async () => { throw new ApiError(status, 'OTHER') }, rotate, storage()))
      .rejects.toMatchObject({ status })
    expect(rotate).not.toHaveBeenCalled()
  })

  it('reads the current CSRF value for both cookie modes', () => {
    expect(csrf('other=1; resto_admin_csrf_dev=a')).toBe('a')
    expect(csrf('__Host-resto_admin_csrf=b')).toBe('b')
    expect(csrf('xresto_admin_csrf_dev=c')).toBeUndefined()
  })
})

it('preserves whole rubles without floating point conversion', () => {
  expect(rubles('257000100000.00').replace(/\s/g, '')).toBe('257000100000₽')
  expect(() => rubles('1.50')).toThrow()
})
