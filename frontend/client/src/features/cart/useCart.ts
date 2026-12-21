import { currentLanguage, tr, type Language } from '../../i18n'
import { createContext, useContext, useMemo, useState } from 'react'
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import type { Account } from '../auth/Access'
import { failure, type Cart, type Line } from './model'
import { RequestError } from '../../api/client'

export type Panel = { product: string; edit?: Line } | { variants: string } | { clear: true }

type Change =
  | { add: string; quantity: number; ids: string[] }
  | { edit: string; quantity: number; ids: string[] }
  | { line: Line; delta: number }
  | { remove: string }
  | { clear: true }

function options(id?: string, client?: Account['client'], language = currentLanguage()) {
  return {
    queryKey: ['cart', id, language], gcTime: 0,
    queryFn: ({ signal }: { signal: AbortSignal }) => client!.authorized<Cart>('get', '/cart', undefined, signal, undefined, language),
    staleTime: 0, retry: false, networkMode: 'always' as const,
  }
}

export function writer(cache: QueryClient, id: string, client: Account['client'], notify: (text: string, reason?: unknown) => void) {
  let confirmed: Cart | undefined
  const path = '/cart/items'
  let tail = Promise.resolve()
  let generation = 0

  function apply(change: Change, cart: Cart, language: Language) {
    const send = (method: 'delete' | 'patch' | 'post', url: string, body?: object) =>
      client.authorized<Cart>(method, url, body, undefined, undefined, language)
    if ('clear' in change) return send('delete', '/cart')
    if ('remove' in change) return send('delete', path + '/' + change.remove)
    if ('edit' in change) return send('patch', path + '/' + change.edit, {
      quantity: change.quantity, modifier_ids: change.ids,
    })
    if ('add' in change) return send('post', path, {
      product_id: change.add, quantity: change.quantity, modifier_ids: change.ids,
    })
    // Resolve each tap against the previous confirmed response, including a new ID after deletion.
    const { line, delta } = change
    const ids = line.selected_modifiers.map(m => m.id)
    const current = cart.items.find(row => row.id === line.id) ?? cart.items.find(row =>
      row.product_id === line.product_id && row.selected_modifiers.length === ids.length &&
      row.selected_modifiers.every(m => ids.includes(m.id)))
    if (!current) return delta > 0
      ? send('post', path, { product_id: line.product_id, quantity: 1, modifier_ids: ids })
      : cart
    const quantity = current.quantity + delta
    return quantity > 0 ? send('patch', path + '/' + current.id, { quantity })
      : send('delete', path + '/' + current.id)
  }

  return (change: Change) => {
    const ticket = generation
    const language = currentLanguage()
    const { queryKey } = options(id, client, language)
    const snapshot = cache.getQueryData<Cart>(queryKey)
    const job = tail.then(async () => {
      if (ticket !== generation) return false
      await cache.cancelQueries({ queryKey })
      const latest = cache.getQueryData<Cart>(queryKey) ?? snapshot
      const cart = confirmed && latest && confirmed.version > latest.version ? confirmed : latest
      if (!cart || cache.getQueryState(queryKey)?.status === 'error') return false
      notify('')
      try {
        const updated = await apply(change, cart, language)
        if (updated === cart) return true
        confirmed = updated
        await cache.cancelQueries({ queryKey })
        if (language === currentLanguage()) {
          cache.setQueryData<Cart>(queryKey, old => old && old.version > updated.version ? old : updated)
        } else {
          await cache.cancelQueries({ queryKey: ['cart', id] })
          await cache.invalidateQueries({ queryKey: ['cart', id] })
        }
        return true
      } catch (error) {
        generation++
        notify(failure(error), error)
        await cache.cancelQueries({ queryKey: ['cart', id] })
        await cache.invalidateQueries({ queryKey: ['cart', id] })
        return false
      }
    })
    // Only taps in this burst need a shared baseline across locale changes.
    const end: Promise<void> = job.then(() => { if (tail === end) confirmed = undefined })
    tail = end
    return job
  }
}

export function useCart(user: Account | undefined, prompt: string) {
  const cache = useQueryClient()
  const [pending, count] = useState(0)
  const [notice, setNotice] = useState<{ owner?: string; text: string; reason?: unknown }>()
  const message = notice?.owner === user?.id ? notice?.reason !== undefined ? failure(notice.reason) : notice?.text ?? '' : ''
  const [panel, open] = useState<Panel>()
  const id = user?.id
  const client = user?.client
  const notify = useMemo(() => (text: string, reason?: unknown) => setNotice({ owner: id, text, reason }), [id])
  const run = useMemo(() => id && client ? writer(cache, id, client, notify) : undefined, [cache, id, client, notify])
  const result = useQuery({ ...options(id, client), enabled: !!client, refetchOnWindowFocus: !pending, refetchOnReconnect: !pending })
  const expired = result.error instanceof RequestError && [401, 403].includes(result.error.status)
  const status = !client ? tr('cart.login', { prompt })
    : expired ? tr('cart.expired', { prompt })
    : result.error ? tr('cart.failed')
    : !result.data ? tr('cart.loading') : ''
  async function write(change: Change) {
    if (!run || status) {
      if (!client) notify(status)
      return false
    }
    count(n => n + 1)
    try { return await run(change) } finally { count(n => n - 1) }
  }
  return {
    fetching: result.isFetching, refresh: result.refetch, signedIn: !!client,
    data: expired ? undefined : result.data, panel, open, write, pending, notify,
    status, message: client ? status || message : message ? status : '',
    retry: result.error && !pending && !expired ? () => result.refetch() : undefined,
  }
}

export const CartContext = createContext<ReturnType<typeof useCart> | null>(null)
export function useBasket() {
  const value = useContext(CartContext)
  if (!value) throw new Error('Missing CartContext')
  return value
}
