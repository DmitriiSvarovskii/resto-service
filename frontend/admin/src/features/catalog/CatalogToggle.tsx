import { useSyncExternalStore, type ReactNode } from 'react'
import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { Pencil } from 'lucide-react'
import { ApiError } from '@/api/http'
import { Switch } from '@/components/ui'
import { catalogSessionKey, get, guardSession, patchCatalogFlag } from '@/features/auth/session'
import { msg, tr } from '@/i18n'
import type { useCatalog } from './Catalog'
import type { ProductPage, SavedCategory, SavedProduct } from './model'

type Row = SavedCategory | SavedProduct
type Notify = ReturnType<typeof useCatalog>['notify']
type Intent = { wanted: boolean; recovering: false } | { wanted?: never; recovering: true }
const intents = new Map<string, Intent>()
const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

function display(key: string, intent?: Intent) {
  if (intent) intents.set(key, intent)
  else intents.delete(key)
  listeners.forEach(listener => listener())
}

function flag(row: Row) {
  return 'is_available' in row ? row.is_available : row.is_active
}

// Cancel pre-write reads before merging a single confirmed row into the latest cache.
export function merge(client: QueryClient, row: Row, membershipChanged: boolean) {
  if (!('is_available' in row)) {
    const categories = { queryKey: ['categories'], exact: true }
    void client.cancelQueries(categories)
    client.setQueryData<SavedCategory[]>(categories.queryKey, rows =>
      rows?.map(item => item.id === row.id ? row : item))
    if (!client.getQueryData(categories.queryKey)) void client.invalidateQueries(categories)
    return
  }
  const queryKey = ['products', 'list']
  const contains = (page?: ProductPage) => page?.items.some(item => item.id === row.id) ?? false
  // A page opened during the write can still be awaiting its first, now stale response.
  const loading = client.getQueryCache().findAll({ queryKey, fetchStatus: 'fetching' })
    .filter(query => !query.state.data)
  for (const query of loading) {
    void client.cancelQueries({ queryKey: query.queryKey, exact: true })
  }
  void client.cancelQueries({ queryKey, predicate: q => contains(q.state.data as ProductPage | undefined) })
  client.setQueriesData<ProductPage>({ queryKey, predicate: q => contains(q.state.data as ProductPage | undefined) },
    page => page && { ...page, items: page.items.map(item => item.id === row.id ? row : item) })
  void client.invalidateQueries({ queryKey, predicate: q => {
    const params = q.queryKey[2] as { is_available?: string } | undefined
    return loading.includes(q) || (membershipChanged && !!params?.is_available)
  } })
  void client.invalidateQueries({ queryKey: ['analytics', 'live'], refetchType: 'none' })
}

async function save(client: QueryClient, key: string, path: string, initial: Row, notify: Notify) {
  const verify = guardSession()
  const endpoint = path + ('is_available' in initial ? '/availability' : '/activity')
  let confirmed = initial
  try {
    // One outstanding write per entity. Coalesce clicks to the last requested value.
    while (true) {
      const intent = intents.get(key)
      if (!intent || intent.recovering || intent.wanted === flag(confirmed)) break
      verify()
      confirmed = await patchCatalogFlag<Row>(endpoint, confirmed.updated_at, flag(confirmed), intent.wanted)
      verify()
    }
    merge(client, confirmed, true)
    const text = 'is_available' in confirmed
      ? msg(confirmed.is_available ? 'catalog.available' : 'catalog.stopped', { name: confirmed.name })
      : 'catalog.categorySaved'
    notify(previous => previous?.error ? previous : { text })
  } catch (error) {
    verify()
    display(key, { recovering: true })
    const api = error instanceof ApiError ? error : undefined
    notify({ error: true, text: api?.code === 'EDIT_CONFLICT'
      ? 'catalog.toggleConflict' : api?.message || 'catalog.couldNotChangeAvailability' })
    if (api?.status === 401 || api?.status === 403) return
    try {
      confirmed = await get<Row>(path, new AbortController().signal)
      verify()
    } catch (readError) {
      verify()
      const missing = readError instanceof ApiError && readError.status === 404
      // The list may already contain a newer server snapshot. Never write the fallback
      // over it or cancel a concurrent refresh when the individual read failed.
      if ('is_available' in initial) {
        void client.invalidateQueries({
          queryKey: ['products', 'list'],
          predicate: query => {
            const page = query.state.data as ProductPage | undefined
            const params = query.queryKey[2] as { is_available?: string } | undefined
            return !!params?.is_available || !!page?.items.some(item => item.id === initial.id)
          },
        }, { cancelRefetch: false })
      } else {
        void client.invalidateQueries({ queryKey: ['categories'], exact: true }, { cancelRefetch: false })
      }
      notify({ error: true, text: readError instanceof ApiError && missing ? readError.message : 'errors.uncertain' })
      return
    }
    merge(client, confirmed, flag(initial) !== flag(confirmed))
  } finally {
    display(key)
  }
}

export function CatalogToggle({ row, notify, onEdit, children }: {
  row: Row; notify: Notify; onEdit: () => void; children?: ReactNode
}) {
  const client = useQueryClient()
  const product = 'is_available' in row
  const path = (product ? '/products/' : '/categories/') + row.id
  const key = catalogSessionKey() + path
  const intent = useSyncExternalStore(subscribe, () => intents.get(key))
  const checked = intent?.wanted ?? flag(row)
  function change(wanted: boolean) {
    const pending = intents.get(key)
    if (pending?.recovering || key !== catalogSessionKey() + path) return
    if (!product && !wanted && !window.confirm(tr('catalog.deactivateThisCategoryAllItsSubcategories'))) return
    display(key, { wanted, recovering: false })
    if (!pending) {
      notify(undefined)
      // A session change invalidates the operation and its notifications.
      void save(client, key, path, row, notify).catch(() => {
        if (key === catalogSessionKey() + path) notify({ error: true, text: 'errors.uncertain' })
      })
    }
  }
  return <>
    {!product && <span className={'badge ' + (checked ? 'success' : 'warning')}>
      {tr(checked ? 'catalog.active' : 'catalog.inactive')}
    </span>}
    <Switch aria-label={product ? tr('catalog.availableToOrderLabel', { value: row.name })
      : tr('catalog.categoryActivity', { name: row.name })}
      checked={checked} disabled={!!intent?.recovering} aria-busy={!!intent} onCheckedChange={change} />
    {children}
    <button className="icon" disabled={!!intent} title={tr('catalog.edit')}
      aria-label={tr('catalog.editLabel', { value: row.name })} onClick={onEdit}><Pencil /></button>
  </>
}
