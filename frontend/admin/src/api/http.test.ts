import { afterEach, expect, it, vi } from 'vitest'
import { discard } from '@/hooks/useDraft'
import { ApiError } from './http'

afterEach(() => { vi.unstubAllGlobals() })

it('asks before losing edits only when the form differs from its baseline', () => {
  const confirm = vi.fn(() => false)
  vi.stubGlobal('window', { confirm })
  expect(discard(false)).toBe(true)
  expect(confirm).not.toHaveBeenCalled()
  expect(discard(true)).toBe(false)
  confirm.mockReturnValueOnce(true)
  expect(discard(true)).toBe(true)
})

it.each([400, 401, 403, 404, 409, 422, 429, 500, 503])('provides a safe localized fallback for %i', status => {
  const error = new ApiError(status, 'PRIVATE_DETAIL')
  expect(error.message).toMatch(/[А-Яа-я]/)
  expect(error.message).not.toContain('PRIVATE_DETAIL')
  expect(error.uncertain).toBe(false)
})

it('distinguishes a refused write from an unconfirmed outcome', () => {
  for (const status of [0, 408, 500, 503]) {
    expect(new ApiError(status, 'UNKNOWN', undefined, true).uncertain).toBe(true)
  }
  const busy = new ApiError(503, 'DATABASE_BUSY', undefined, true)
  expect(busy.uncertain).toBe(false)
  expect(busy.message).toContain('База данных занята')
  expect(new ApiError(429, 'AUTH_RATE_LIMITED', 30).message).toContain('30 с.')
  expect(new ApiError(429, 'AUTH_RATE_LIMITED', Infinity).message).not.toContain('Infinity')
  expect(new ApiError(422, 'VALIDATION_ERROR', undefined, true).uncertain).toBe(false)
})
