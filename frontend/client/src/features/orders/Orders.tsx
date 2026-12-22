import '../../styles/orders.css'
import { currentLanguage, tr, num } from '../../i18n'
import { LanguageSwitch } from '../../i18n/Language'
import { memo, useCallback, useEffect, useMemo } from 'react'
import { useInfiniteQuery, useIsFetching, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ChevronRight } from 'lucide-react'
import { useNavigate, useLocation } from 'react-router-dom'
import { Button, IconButton, Notice } from '../../components/ui'
import { backButton } from '../auth/telegram'
import type { Account } from '../auth/Access'
import { rupees } from '../catalog/model'
import { date, denied, fulfillment, group, interval, message, names, orderPath, states,
  type Page, type Summary } from './model'
import { OrderDetails } from './OrderDetails'

const OrderCard = memo(function OrderCard({ row }: { row: Summary; language: string }) {
  const navigate = useNavigate()
  const { search } = useLocation()
  return <button className="order-card summary"
    onClick={() => navigate(orderPath(row.id) + search, { state: { fromOrders: true } })}>
    <span className="split"><strong>{tr('orders.number', { number: row.order_number })}</strong><ChevronRight size={19} /></span>
    <time dateTime={row.created_at}>{date(row.created_at)}</time>
    <span className="order-meta"><b className={row.status}>{states[row.status] ?? tr('orders.unknown')}</b> · {fulfillment(row.fulfillment_type)}</span>
    <span className="order-names">{row.product_names?.length ? names(row.product_names, row.total_items) : tr('orders.summary')}</span>
    <span className="split"><small>{tr('orders.units', { count: row.total_units, units: num(row.total_units) })}</small><strong>{rupees(row.total)}</strong></span>
  </button>
})

function OrderList({ user, home }: { user: Account; home: () => void }) {
  const cache = useQueryClient()
  const queryKey = ['orders', user.id]
  const list = useInfiniteQuery({
    queryKey, initialPageParam: { page: 1, head: '', total: 0 }, staleTime: 0, gcTime: 120_000, retry: false,
    queryFn: async ({ pageParam, signal }): Promise<Page> => {
      const { page, head, total } = pageParam
      // The first page detects insertions. A shifted boundary invalidates every later page.
      if (page > 1 && head) {
        const previous = cache.getQueryData<{ pages: Page[] }>(queryKey)?.pages
        const saved = previous?.[page - 1]
        if (previous?.[0]?.items[0]?.id === head && saved && saved.total === total &&
          saved.items.every(row => !interval(row.status))) return saved
      }
      return user.client.authorized<Page>('get', '/orders?page=' + page + '&page_size=8', undefined, signal)
    },
    getNextPageParam: (page, pages) => page.page < page.total_pages
      ? { page: page.page + 1, head: pages[0].items[0]?.id ?? '', total: pages[0].total ?? 0 } : undefined,
    refetchInterval: query => !denied(query.state.error) &&
      query.state.data?.pages.some(page => page.items.some(row => interval(row.status))) ? 18000 : false,
    refetchIntervalInBackground: false,
  })
  const { active, past } = useMemo(() => group(list.data?.pages ?? []), [list.data])
  if (list.isPending) return <Notice>{tr('orders.listLoading')}</Notice>
  if (denied(list.error)) return <Notice>{message(list.error)}</Notice>
  function section(title: string, rows: Summary[]) {
    return rows.length > 0 && <section>
      <h3>{title}</h3>
      {rows.map(row => <OrderCard key={row.id} language={currentLanguage()} row={row} />)}
    </section>
  }
  return <>
    {list.error && <Notice retry={() => list.isFetchNextPageError ? list.fetchNextPage() : list.refetch()}>
      {message(list.error)}
    </Notice>}
    {!list.error && !active.length && !past.length && <div className="notice">
      {tr('orders.empty')}<br /><Button onClick={home}>{tr('orders.menu')}</Button>
    </div>}
    {section(tr('orders.active'), active)}
    {section(tr('orders.past'), past)}
    {list.hasNextPage && !list.isFetchNextPageError && <button className="more-orders" disabled={list.isFetching}
      onClick={() => list.fetchNextPage()}>{list.isFetchingNextPage ? tr('common.loading') : tr('orders.next')}</button>}
  </>
}

export function Orders({ user, id, home, prompt }: {
  user?: Account; id?: string; home: () => void; prompt: string
}) {
  const navigate = useNavigate()
  const { state, search } = useLocation()
  const signingIn = useIsFetching({ queryKey: ['profile'] }) > 0
  const back = useCallback(() => {
    if (id ? state?.fromOrders : state?.fromMenu) navigate(-1)
    else if (id) navigate('/orders' + search, { replace: true })
    else home()
  }, [id, state, search, home, navigate])
  const detail = user && id && /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(id)
  useEffect(() => {
    if (!detail) return backButton(back)
  }, [detail, back])
  if (detail && user && id) return <OrderDetails key={user.id + id} user={user} id={id} back={back} />
  return <main className="orders pad">
    <header><IconButton label={tr('common.back')} onClick={back}><ArrowLeft /></IconButton><h2>{tr('common.orders')}</h2><LanguageSwitch /></header>
    {!user ? <Notice>{signingIn ? tr('auth.signing') : prompt}</Notice> : id ? <Notice>{tr('orders.missing')}</Notice> : <OrderList user={user} home={home} />}
  </main>
}
