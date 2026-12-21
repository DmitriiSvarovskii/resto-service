import { tr, num } from '../../i18n'
import { LanguageSwitch } from '../../i18n/Language'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useInfiniteQuery, useIsFetching, useQuery } from '@tanstack/react-query'
import { ArrowLeft, ChevronRight } from 'lucide-react'
import { useNavigate, useLocation } from 'react-router-dom'
import { Button, IconButton, Notice } from '../../components/ui'
import { backButton } from '../auth/telegram'
import type { Account } from '../auth/Access'
import { rupees } from '../catalog/model'
import { date, denied, fulfillment, group, interval, message, names, orderPath, states,
  type Order, type Page, type Summary } from './model'
import { OrderDetails } from './OrderDetails'

function OrderCard({ user, row }: { user: Account; row: Summary }) {
  const navigate = useNavigate()
  const { search } = useLocation()
  const button = useRef<HTMLButtonElement>(null)
  const [visible, show] = useState(false)
  useEffect(() => {
    if (!window.IntersectionObserver) {
      show(true)
      return
    }
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        show(true)
        observer.disconnect()
      }
    })
    observer.observe(button.current!)
    return () => observer.disconnect()
  }, [])
  // The list endpoint has counts only. Keep just the immutable items in this cache.
  const composition = useQuery({
    queryKey: ['order-names', user.id, row.id], enabled: visible, staleTime: Infinity,
    queryFn: async ({ signal }) => {
      const result = await user.client.authorized<Order>('get', orderPath(row.id), undefined, signal)
      return result.items
    },
  })
  return <button className="order-card summary" ref={button}
    onClick={() => navigate(orderPath(row.id) + search, { state: { fromOrders: true } })}>
    <span className="split"><strong>{tr('orders.number', { number: row.order_number })}</strong><ChevronRight size={19} /></span>
    <time dateTime={row.created_at}>{date(row.created_at)}</time>
    <span className="order-meta"><b className={row.status}>{states[row.status] ?? tr('orders.unknown')}</b> · {fulfillment(row.fulfillment_type)}</span>
    <span className="order-names">{composition.data ? names(composition.data) : (composition.error ? tr('orders.summary') : tr('orders.itemsLoading'))}</span>
    <span className="split"><small>{tr('orders.units', { count: row.total_units, units: num(row.total_units) })}</small><strong>{rupees(row.total)}</strong></span>
  </button>
}

function OrderList({ user, home }: { user: Account; home: () => void }) {
  const list = useInfiniteQuery({
    queryKey: ['orders', user.id], initialPageParam: 1, staleTime: 0,
    queryFn: ({ pageParam, signal }) => user.client.authorized<Page>(
      'get', '/orders?page=' + pageParam + '&page_size=8', undefined, signal),
    getNextPageParam: page => page.page < page.total_pages ? page.page + 1 : undefined,
    refetchInterval: query => !denied(query.state.error) &&
      query.state.data?.pages.some(page => page.items.some(row => interval(row.status))) ? 18000 : false,
    refetchIntervalInBackground: false,
  })
  const { active, past } = group(list.data?.pages ?? [])
  if (list.isPending) return <Notice>{tr('orders.listLoading')}</Notice>
  if (denied(list.error)) return <Notice>{message(list.error)}</Notice>
  function section(title: string, rows: Summary[]) {
    return rows.length > 0 && <section>
      <h3>{title}</h3>
      {rows.map(row => <OrderCard key={row.id} user={user} row={row} />)}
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
