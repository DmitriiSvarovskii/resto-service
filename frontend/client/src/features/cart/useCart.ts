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

function options(id?: string, client?: Account['client']) {
  return {
    queryKey: ['cart', id],
    queryFn: ({ signal }: { signal: AbortSignal }) => client!.authorized<Cart>('get', '/cart', undefined, signal),
    staleTime: 0, retry: false, networkMode: 'always' as const,
  }
}

export function writer(cache: QueryClient, id: string, client: Account['client'], notify: (text: string) => void) {
  const query = options(id, client)
  const { queryKey } = query
  const path = '/cart/items'
  const send = client.authorized<Cart>
  let tail = Promise.resolve()
  let generation = 0

  function apply(change: Change, cart: Cart) {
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
    const job = tail.then(async () => {
      if (ticket !== generation) return false
      await cache.cancelQueries({ queryKey })
      const cart = cache.getQueryData<Cart>(queryKey)
      if (!cart || cache.getQueryState(queryKey)?.status === 'error') return false
      notify('')
      try {
        const updated = await apply(change, cart)
        await cache.cancelQueries({ queryKey })
        cache.setQueryData<Cart>(queryKey, old => old && old.version > updated.version ? old : updated)
        return true
      } catch (error) {
        generation++
        notify(failure(error))
        await cache.cancelQueries({ queryKey })
        await cache.prefetchQuery(query)
        return false
      }
    })
    tail = job.then(() => undefined)
    return job
  }
}

export function useCart(user: Account | undefined, prompt: string) {
  const cache = useQueryClient()
  const [pending, count] = useState(0)
  const [notice, setNotice] = useState<{ owner?: string; text: string }>()
  const message = notice?.owner === user?.id ? notice?.text ?? '' : ''
  const [panel, open] = useState<Panel>()
  const id = user?.id
  const client = user?.client
  const notify = useMemo(() => (text: string) => setNotice({ owner: id, text }), [id])
  const run = useMemo(() => id && client ? writer(cache, id, client, notify) : undefined, [cache, id, client, notify])
  const result = useQuery({ ...options(id, client), enabled: !!client, refetchOnWindowFocus: !pending, refetchOnReconnect: !pending })
  const expired = result.error instanceof RequestError && [401, 403].includes(result.error.status)
  const status = !client ? 'Для корзины нужен вход. ' + prompt
    : expired ? 'Войдите заново. ' + prompt
    : result.error ? 'Не удалось обновить корзину. Проверьте сеть.'
    : !result.data ? 'Загружаем корзину…' : ''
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
