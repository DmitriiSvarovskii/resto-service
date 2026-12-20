import { ApiError } from '@/api/http'

export function expired(error: unknown) {
  return error instanceof ApiError && error.status === 401 &&
    ['ADMIN_ACCESS_EXPIRED', 'ADMIN_AUTH_REQUIRED'].includes(error.code)
}

export function singleFlight<T>(work: () => Promise<T>) {
  let pending: Promise<T> | undefined
  return () => pending ??= work().finally(() => { pending = undefined })
}

// Caller holds the origin-wide Web Lock. Keep the fence even across reloads
// if the server may have consumed the cookie but the response was lost.
export async function restore<T>(me: () => Promise<T>, rotate: () => Promise<T>,
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>) {
  try {
    return await me()
  } catch (error) {
    if (!expired(error)) throw error
  }
  if (storage.getItem(fence)) throw new ApiError(401, 'ADMIN_SESSION_INVALID')
  storage.setItem(fence, '1')
  const session = await rotate()
  storage.removeItem(fence)
  return session
}

export const fence = 'resto:rotation-pending'
