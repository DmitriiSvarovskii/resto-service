import { currentLanguage, tr, type Language } from '../../i18n'
import { createContext, useCallback, useContext, useLayoutEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import type { Product } from '../catalog/model'
import type { Account } from '../auth/Access'
import { failure, type Cart, type Line } from './model'
import { RequestError } from '../../api/client'

export type Panel = { product: string; edit?: Line } | { variants: string } | { clear: true }

type Change =
  | { add: string; product?: Product; quantity: number; ids: string[] }
  | { edit: string; quantity: number; ids: string[] }
  | { line: Line; delta: number }
  | { remove: Line }
  | { clear: true }

function variant(product: string, ids: string[]) {
  return product + ':' + [...ids].sort().join(',')
}

const keyOf = (line: Line) => variant(line.product_id, line.selected_modifiers.map(m => m.id))

type Job = { change: Change; key: string; language: Language; before: number; callbacks: Array<(ok: boolean) => void> }

function finish(job: Job, ok: boolean) {
  for (const resolve of job.callbacks) resolve(ok)
}

// Project quantities only. Temporary rows never enter the server cache or a request.
function project(base: Cart, jobs: Job[], language: Language): Cart {
  const rows = new Map(base.items.map(line => [keyOf(line), line] as const))
  for (const { change, key, before, language: source } of jobs) {
    if ('clear' in change) { rows.clear(); continue }
    const line = rows.get(key)
    if ('remove' in change || 'line' in change) {
      if (!line || line.quantity !== before) continue
      const quantity = 'remove' in change ? 0 : line.quantity + change.delta
      if (quantity <= 0) rows.delete(key)
      else rows.set(key, { ...line, quantity })
    } else if ('edit' in change) {
      // Selection edits can merge two lines. Leave their identity to the server.
      if (line && line.id === change.edit) rows.set(key, { ...line, quantity: change.quantity })
    } else if (line) {
      rows.set(key, { ...line, quantity: line.quantity + change.quantity })
    } else if (change.product) {
      const p = change.product
      rows.set(key, {
        id: 'pending:' + key, product_id: p.id, product_name: source === language ? p.name : '…',
        image_url: p.image_url, quantity: change.quantity, is_available: p.is_available, issues: [],
        selected_modifiers: p.modifier_groups.flatMap(g => g.modifiers.filter(m => change.ids.includes(m.id))
          .map(m => ({ id: m.id, name: source === language ? m.name : '…', price_delta: m.price_delta }))),
        unit_total: '', previous_unit_total: null, item_total: '',
      })
    }
  }
  const items = [...rows.values()]
  return { ...base, items, total_units: items.reduce((n, row) => n + row.quantity, 0), can_checkout: false }
}

function options(id?: string, client?: Account['client'], language = currentLanguage()) {
  return {
    queryKey: ['cart', id, language], gcTime: 0,
    queryFn: async ({ signal, client: cache }: { signal: AbortSignal; client: QueryClient }) => {
      const cart = await client!.authorized<Cart>('get', '/cart', undefined, signal, undefined, language)
      const previous = cache.getQueryData<Cart>(['cart', id, language])
      if (previous && cart.version < previous.version) throw new RequestError(409)
      return cart
    },
    staleTime: 0, retry: false, networkMode: 'always' as const,
  }
}

export function writer(cache: QueryClient, id: string, client: Account['client'],
  notify: (text: string, reason?: unknown) => void, render: () => void = () => {}) {
  const jobs: Job[] = []
  const prefix = ['cart', id]
  let recovering: string | undefined
  let running = false
  let active = true
  const current = () => options(id, client)
  const snapshot = () => cache.getQueryData<Cart>(current().queryKey)

  function apply(change: Change, cart: Cart, language: Language) {
    const path = '/cart/items'
    const send = (method: 'delete' | 'patch' | 'post', url: string, body?: object) =>
      client.authorized<Cart>(method, url, body, undefined, undefined, language, cart.version)
    if ('clear' in change) return send('delete', '/cart')
    if ('edit' in change) return send('patch', path + '/' + change.edit, {
      quantity: change.quantity, modifier_ids: change.ids,
    })
    if ('add' in change) return send('post', path, {
      product_id: change.add, quantity: change.quantity, modifier_ids: change.ids,
    })
    const source = 'remove' in change ? change.remove : change.line
    const key = keyOf(source)
    const row = cart.items.find(item => keyOf(item) === key)
    if (!row || (source.id !== row.id && !source.id.startsWith('pending:'))) throw new RequestError(409)
    const quantity = 'remove' in change ? 0 : row.quantity + change.delta
    if (quantity > 1000) throw new RequestError(422)
    return quantity > 0 ? send('patch', path + '/' + row.id, { quantity })
      : send('delete', path + '/' + row.id)
  }

  async function reconcile(key: string) {
    recovering = key
    render()
    try {
      await cache.cancelQueries({ queryKey: prefix })
      await cache.fetchQuery(current())
    } finally {
      recovering = undefined
    }
  }

  async function drain() {
    running = true
    try {
      while (jobs.length) {
        const head = jobs[0]
        const language = currentLanguage()
        let sentVersion: number | undefined
        try {
          await cache.cancelQueries({ queryKey: prefix })
          const base = snapshot() ?? await cache.fetchQuery<Cart>(current())
          if (!active) return
          // A failed write or another device may have changed the basis of a queued delta.
          if (!('add' in head.change) && !('clear' in head.change) &&
            base.items.find(row => keyOf(row) === head.key)?.quantity !== head.before) {
            throw new RequestError(409, 'CART_CHANGED')
          }
          sentVersion = base.version
          const updated = await apply(head.change, base, language)
          if (!active) return
          await cache.cancelQueries({ queryKey: prefix })
          if (!active) return
          if (updated.version <= base.version || updated.version < (snapshot()?.version ?? 0)) {
            throw new RequestError(409)
          }
          if (language === currentLanguage()) cache.setQueryData(current().queryKey, updated)
          jobs.shift()
          finish(head, true)
        } catch (error) {
          if (!active) return
          notify(failure(error), error)
          jobs.shift()
          finish(head, false)
          // Never replay a failed add or rebase its dependent actions onto a different row.
          await reconcile(head.key)
          if (!active) return
          const reconciled = snapshot()
          const fresh = reconciled?.items.find(row => keyOf(row) === head.key)
          const nextForRow = jobs.find(job => job.key === head.key)
          const uncertain = error instanceof RequestError && (!error.status || error.status >= 500)
          const aligned = uncertain && sentVersion !== undefined && reconciled?.version === sentVersion + 1 &&
            'line' in head.change && fresh && fresh.id === head.change.line.id &&
            fresh.quantity === head.before + head.change.delta && nextForRow?.before === fresh.quantity
          for (let i = jobs.length - 1; i >= 0; i--) {
            const next = jobs[i]
            if ('clear' in head.change || 'clear' in next.change || (next.key === head.key && (!aligned || 'add' in next.change))) {
              finish(jobs.splice(i, 1)[0], false)
            }
          }
          continue
        }
        if (language !== currentLanguage()) await reconcile(head.key)
        render()
      }
    } catch (error) {
      for (const job of jobs.splice(0)) finish(job, false)
      if (active) notify(failure(error), error)
    } finally {
      running = false
      if (active) render()
    }
  }

  function enqueue(change: Change): Promise<boolean> {
    const base = snapshot()
    if (!active || !base || cache.getQueryState(current().queryKey)?.status === 'error') return Promise.resolve(false)
    const edited = 'edit' in change ? base.items.find(row => row.id === change.edit) : undefined
    if ('edit' in change && !edited) {
      notify(tr('cart.changed'))
      return Promise.resolve(false)
    }
    const key = 'add' in change ? variant(change.add, change.ids)
      : 'line' in change ? keyOf(change.line) : 'remove' in change ? keyOf(change.remove)
      : edited ? keyOf(edited) : '*'
    if (recovering === key || recovering === '*') {
      notify(tr('cart.unknown'))
      return Promise.resolve(false)
    }
    if (!running) notify('')
    return new Promise<boolean>(resolve => {
      const tail = jobs.at(-1)
      // Only combine unsent changes, never mutate the in-flight request.
      if (jobs.length > 1 && tail && tail.key === key && 'line' in change && 'line' in tail.change) {
        const delta = tail.change.delta + change.delta
        tail.callbacks.push(resolve)
        if (delta === 0) {
          jobs.pop()
          finish(tail, true)
        } else {
          tail.change = { ...tail.change, delta }
        }
      } else {
        const language = currentLanguage()
        const shown = jobs.length ? project(base, jobs, language) : base
        const before = shown.items.find(row => keyOf(row) === key)?.quantity ?? 0
        jobs.push({ key, change, language, before, callbacks: [resolve] })
      }
      render()
      if (!running) void drain()
    })
  }

  return Object.assign(enqueue, {
    mount: () => {
      active = true
      return () => {
        active = false
        for (const job of jobs.splice(0)) finish(job, false)
      }
    },
    pending: () => running || jobs.length > 0,
    busy: (line: Line) => {
      const key = keyOf(line)
      return jobs.some(job => job.key === key)
    },
    view: (base: Cart) => jobs.length ? project(base, jobs, currentLanguage()) : base,
  })
}

export function useCart(user: Account | undefined, prompt: string, visible = true) {
  const cache = useQueryClient()
  const [, update] = useState(0)
  const [notice, setNotice] = useState<{ owner?: string; text: string; reason?: unknown }>()
  const message = notice?.owner === user?.id ? notice?.reason !== undefined ? failure(notice.reason) : notice?.text ?? '' : ''
  const [panel, open] = useState<Panel>()
  const id = user?.id
  const client = user?.client
  const notify = useMemo(() => (text: string, reason?: unknown) => setNotice({ owner: id, text, reason }), [id])
  const run = useMemo(() => id && client ? writer(cache, id, client, notify, () => update(n => n + 1)) : undefined, [cache, id, client, notify])
  useLayoutEffect(() => run?.mount(), [run])
  const pending = !!run?.pending() // Includes reconciliation reads.
  const result = useQuery({
    ...options(id, client), enabled: visible && !!client && !pending, staleTime: Infinity,
    refetchOnWindowFocus: 'always', refetchOnReconnect: 'always', refetchOnMount: 'always',
  })
  const refetch = result.refetch
  const refresh = useCallback(async (params?: { cancelRefetch?: boolean }) => {
    if (!run?.pending()) await refetch(params)
  }, [run, refetch])
  const expired = result.error instanceof RequestError && [401, 403].includes(result.error.status)
  const status = !client ? tr('cart.login', { prompt })
    : expired ? tr('cart.expired', { prompt })
    : result.error ? tr('cart.failed')
    : !result.data ? tr('cart.loading') : ''
  const write = useCallback((change: Change) => {
    if (!run || status) {
      notify(status)
      return Promise.resolve(false)
    }
    return run(change)
  }, [run, status, notify])
  const language = currentLanguage()
  // The writer mutates its queue between server responses, even when the cache is unchanged.
  const base = expired || !run ? undefined : cache.getQueryData<Cart>(options(id, client, language).queryKey) ?? result.data
  const data = base && run?.view(base)
  return {
    fetching: result.isFetching, refresh, updatedAt: result.dataUpdatedAt, signedIn: !!client,
    data, busy: run?.busy, panel, open, write, pending, notify,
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
