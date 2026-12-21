import { useRestaurant } from '@/hooks/useRestaurant'
import { tr, num } from '@/i18n'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { RefreshCw, Search, ArrowRight, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react'
import { get } from '@/features/auth/session'
import { Button, Input } from '@/components/ui'
import { State } from '@/components/State'
import { date, rupees } from '@/utils'
import { methods, statuses, type Order, type OrderPage } from './types'

import { Badge, OrderDetails } from './Details'
import { listOptions } from './management'

function Filter({ label, options, value, change }: {
  label: string; options: string[][]; value: string; change: (value: string) => void
}) {
  return <div className="relative">
    <select className="field" aria-label={label} value={value} onChange={event => change(event.target.value)}>
      <option value="">{label}</option>
      {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
    </select>
    <ChevronDown className="caret" />
  </div>
}

export function Orders({ recent = false }: { recent?: boolean }) {
  const zone = useRestaurant().data?.timezone
  const [page, setPage] = useState(1)
  const [search, setSearch] = useSearchParams()
  const status = search.get('active_only') === 'true' ? 'active' : search.get('status') || ''
  function setStatus(value: string) {
    setSearch(value === 'active' ? { active_only: 'true' } : value ? { status: value } : {}, { replace: true })
  }
  const [method, setMethod] = useState('')
  const [selected, select] = useState<Order>()
  const [number, setNumber] = useState('')
  const [draft, setDraft] = useState('')
  const options = listOptions(page, recent, status, method, number)
  const { data, error, refetch, isFetching } = useQuery({
    ...options,
    queryFn: ({ signal }) => get<OrderPage>('/orders', signal, options.queryKey[1]),
  })
  return <section className="panel">
    {recent ? <header className="panel-head"><h2>{tr('orders.recentOrders')}</h2>
      <Link to="/orders">{tr('orders.allOrders')} <ArrowRight /></Link></header> :
      <div className="filters">
        <form className="number-search" onSubmit={event => {
          event.preventDefault()
          if (draft && !BigInt(draft)) return
          setNumber(draft)
          setPage(1)
        }}>
          <Input aria-label={tr('orders.orderNumber')} inputMode="numeric" placeholder={tr('orders.orderNumber')}
            value={draft} onChange={event => {
              const value = event.target.value
              if (value && (!/^[0-9]{1,19}$/.test(value) || BigInt(value) > 9223372036854775807n)) return
              setDraft(value)
            }} />
          <button className="icon" disabled={!!draft && !BigInt(draft)} aria-label={tr('orders.findOrder')}><Search /></button>
        </form>
        <Filter label={tr('orders.allStatuses')} options={[['active', tr('orders.activeOrders')], ...Object.entries(statuses).map(([k, v]) => [k, tr(v[0])])]}
          value={status} change={value => { setStatus(value); setPage(1) }} />
        <Filter label={tr('orders.allFulfillmentTypes')} options={Object.entries(methods).map(([k, v]) => [k, tr(v)])}
          value={method} change={value => { setMethod(value); setPage(1) }} />
        {(status || method || draft || number) && <button className="link" onClick={() => {
          setNumber(''); setDraft(''); setMethod(''); setStatus(''); setPage(1)
        }}>{tr('catalog.reset')}</button>}
        <Button className="outline-btn" disabled={isFetching} onClick={() => refetch()}>
          <RefreshCw className={isFetching ? 'animate-spin' : ''} /> {tr('catalog.refresh')}
        </Button>
      </div>}
    {error && data && <div role="alert" className="notice danger">{tr('orders.couldNotRefreshTheListShowing')}</div>}
    {!data ? <State error={error} retry={refetch} /> :
      <>
        {!data.items.length ? <State text={number || status || method ? tr('orders.noOrdersMatchTheseFilters') : tr('orders.noOrdersYet')} /> :
          <div className="table-wrap">
            <table>
              <thead><tr>{[tr('orders.orderLabel'), tr('orders.dateAndTime'), tr('orders.customer'), tr('orders.fulfillment'), tr('orders.status'), tr('orders.amount')].map(
                title => <th scope="col" key={title}>{title}</th>)}</tr></thead>
              <tbody>{data.items.map(item => <tr key={item.id} onClick={() => select(item)}>
                <td><button className="link" aria-label={tr('orders.openOrder', { value: item.order_number })}>{tr('orders.number', { value: item.order_number })}</button></td>
                <td>{date(item.created_at, zone)}</td><td>{item.customer_name}{item.customer_phone && <p>{item.customer_phone}</p>}</td>
                <td>{tr(methods[item.fulfillment_type])}</td><td><Badge status={item.status} /></td>
                <td>{rupees(item.total)}</td>
              </tr>)}</tbody>
            </table>
          </div>}
        {!recent && (data.total > 0 || page > 1) && <footer>
          <span>{tr('catalog.total')} {num(data.total)}</span>
          <Button className="outline-btn" aria-label={tr('catalog.back')} disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
          {page <= data.total_pages ? tr('orders.page', { page: num(page), pages: num(data.total_pages) }) : tr('catalog.noEntries')}
          <Button className="outline-btn" aria-label={tr('catalog.next')} disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
        </footer>}
      </>}
    {selected && <OrderDetails order={selected} close={() => select(undefined)} />}
  </section>
}
