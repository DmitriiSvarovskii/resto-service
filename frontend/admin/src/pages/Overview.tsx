import { tr, renderMessage, num } from '@/i18n'
import { formatDay, percent } from '@/i18n/format'

import { lazy, Suspense, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, RefreshCw } from 'lucide-react'
import { Button, Input } from '@/components/ui'
import { get } from '@/features/auth/session'
import { Badge, OrderDetails } from '@/features/orders/Details'
import { methods, statuses, type Status } from '@/features/orders/types'
import { useRestaurant } from '@/hooks/useRestaurant'
import { rupees } from '@/utils'
import { average, inRupees, interval, liveOptions, local, midnightDelay, periodKey, presets, validRange,
  type Live, type Period, type Range, type Recent } from '@/features/analytics/model'
import '@/features/analytics/overview.css'

const Chart = lazy(() => import('@/features/analytics/Chart').then(m => ({ default: m.Chart })))

function Picker({ range, apply }: { range: Range; apply: (next: Range) => void }) {
  const [kind, pick] = useState(range.period)
  const [from, start] = useState(range.date_from ?? '')
  const [to, end] = useState(range.date_to ?? '')
  return <form className="period-picker" onSubmit={event => {
    event.preventDefault()
    if (validRange(from, to)) apply({ period: 'custom', date_from: from, date_to: to })
  }}>
    <select className="field" aria-label={tr('analytics.analyticsPeriod')} value={kind} onChange={event => {
      const period = event.target.value as Range['period']
      pick(period)
      if (period !== 'custom') apply({ period })
    }}>
      {Object.entries(presets).map(([id, name]) => <option value={id} key={id}>{tr(name)}</option>)}
    </select>
    {kind === 'custom' && <>
      <Input type="date" aria-label={tr('analytics.from')} value={from} onChange={event => start(event.target.value)} />
      <Input type="date" aria-label={tr('analytics.to')} value={to} onChange={event => end(event.target.value)} />
      <Button type="submit" disabled={!validRange(from, to)}>{tr('analytics.apply')}</Button>
      {!validRange(from, to) && <p>{tr('analytics.selectARangeOf1To')}</p>}
    </>}
  </form>
}

export function HistoryPanels({ data }: { data: Period }) {
  const total = data.summary.created_count
  return <>
    <Suspense fallback={<div className="analytics-pair" aria-busy="true">
      {[0, 1].map(key => <div className="metric-chart" key={key}><div className="plot-body" /></div>)}
    </div>}>
      <div className="analytics-pair"><Chart data={data} /><Chart data={data} money /></div>
    </Suspense>
    <div className="analytics-pair">
      <section className="panel stats-panel">
        <h2>{tr('analytics.orderStatuses')}</h2><p>{tr('analytics.currentStatusOfOrdersPlacedDuring')}</p>
        {!total ? <p>{tr('analytics.noOrders')}</p> : (Object.keys(statuses) as Status[]).map(status => {
          const count = data.status_counts[status]
          return <div key={status} className="status-bar">
            <Badge status={status} /><div className="track"><div className={statuses[status][1]}
              style={{ width: count * 100 / total + '%' }} /></div><b>{num(count)}</b>
          </div>
        })}
      </section>
      <section className="panel stats-panel"><h2>{tr('analytics.fulfillmentMethods')}</h2><p>{tr('analytics.ordersPlacedDuringThisPeriod')}</p>
        {!total ? <p>{tr('analytics.noOrders')}</p> : (Object.keys(methods) as (keyof typeof methods)[]).map(key => {
          const item = data.fulfillment[key]
          return <div className="method-bar" key={key}>
            <div className="line"><b>{tr(methods[key])}</b>{num(item.count)} · {percent(item.percent)}</div>
            <div className="track"><div className={key === 'DELIVERY' ? 'primary' : 'success'}
              style={{ width: (item.percent ?? '0') + '%' }} /></div>
          </div>
        })}
      </section>
    </div>
    <section className="panel stats-panel">
      <h2>{tr('analytics.popularDishes')}</h2><p>{tr('analytics.completedOrdersIncludesExtrasExcludesDelivery')}</p>
      {!data.top_products.length && <p>{tr('analytics.noDishesSold')}</p>}
      {data.top_products.map(product => <div key={product.product_id} className="top-dish">
        <div><b>{product.snapshot_name}</b>
          {product.current_name && product.current_name !== product.snapshot_name && <p>{tr('analytics.currentName')} {product.current_name}</p>}
          {product.is_active === false && <span className="badge warning">{tr('catalog.inactiveLabel')}</span>}</div>
        <span>{tr('analytics.units', { count: product.units, value: num(product.units) })}</span><b>{rupees(product.amount)}</b>
      </div>)}
    </section>
  </>
}

export function Operations({ data }: { data: Live }) {
  const [order, select] = useState<Recent>()
  return <>
    <section className="panel">
      <header className="panel-head"><h2>{tr('orders.recentOrders')}</h2><Link to="/orders">{tr('orders.allOrders')} <ArrowRight /></Link></header>
      {!data.recent_orders.length && <p className="stats-panel">{tr('orders.noOrdersYet')}</p>}
      {data.recent_orders.map(item => <button key={item.id} className="recent-row" onClick={() => select(item)}>
        <b>{tr('orders.number', { value: item.order_number })}</b>
        <span>{local(item.created_at, data.timezone, { dateStyle: 'short', timeStyle: 'short' })}</span>
        <span>{tr(methods[item.fulfillment_type])}</span><Badge status={item.status} /><b>{rupees(item.total)}</b>
      </button>)}
    </section>
    <section className="panel stats-panel"><h2>{tr('analytics.soldOut')}</h2>
      <div className="analytics-pair">
        {(['products', 'modifiers'] as const).map(key => <div key={key}>
          <Link className="line link" to={key === 'products' ? '/products?is_active=true&is_available=false' : '/modifiers'}>
            {key === 'products' ? tr('navigation.dishes') : tr('navigation.modifiers')} · {num(data.stop_list[key].count)}<ArrowRight />
          </Link>
          {data.stop_list[key].items.map(item => <p key={item.id}>{item.name}</p>)}
        </div>)}
      </div>
    </section>
    {order && <OrderDetails readOnly order={order} close={() => select(undefined)} />}
  </>
}

export function Overview() {
  const restaurantQuery = useRestaurant()
  const restaurant = restaurantQuery.data
  const client = useQueryClient()
  const selection = ['overview-selection']
  const [range, setRange] = useState<Range>(() => client.getQueryData<Range>(selection) ?? { period: 'today' })
  function apply(next: Range) {
    client.setQueryDefaults(selection, { gcTime: Infinity })
    client.setQueryData(selection, next)
    setRange(next)
  }
  const live = useQuery({
    ...liveOptions, select: inRupees<Live>, queryFn: ({ signal }) => get<Live>('/analytics/live', signal),
  })
  const history = useQuery<Period>({
    enabled: !!restaurant || !restaurantQuery.isPending,
    select: inRupees<Period>,
    queryKey: periodKey(range, restaurant?.timezone),
    queryFn: ({ signal }) => get<Period>('/analytics/period', signal, range),
    refetchInterval: query => interval(query.state.data), refetchIntervalInBackground: false,
    refetchOnWindowFocus: 'always', staleTime: 0,
  })
  const { data, refetch } = history
  const midnight = data?.next_local_midnight
  useEffect(() => {
    if (!midnight || range.period === 'custom') return
    const delay = midnightDelay(midnight)
    const timer = window.setTimeout(() => {
      if (!document.hidden) void refetch()
    }, delay)
    return () => window.clearTimeout(timer)
  }, [midnight, range.period, refetch])

  const summary = data?.summary
  const active = live.data?.active_count
  const showPreset = !data || range.period === 'custom' || (!history.isFetching && !history.error)
  return <div className="overview">
    <div className="line dashboard-controls">
      <Picker range={range} apply={apply} />
      <Button className="outline-btn" disabled={live.isFetching || history.isFetching}
        onClick={() => { live.refetch(); history.refetch() }}><RefreshCw />{tr('catalog.refresh')}</Button>
    </div>
    <div className="line period-label">
      <b>{tr('analytics.selectedPeriod')}{showPreset && ' · ' + tr(presets[range.period])}{data && ' · ' + formatDay(data.period.date_from) +
        (data.period.date_to === data.period.date_from ? '' : ' — ' + formatDay(data.period.date_to))}</b>
      <span>{data?.timezone ?? restaurant?.timezone}
        {data && (interval(data) ? tr('analytics.through', { value: local(data.as_of, data.timezone, { timeStyle: 'short' }) }) : tr('analytics.fullDays'))}
        {(history.isFetching || live.isFetching) && tr('analytics.updating')}</span>
    </div>
    {history.error && <div role="alert" className="notice danger">{tr('analytics.selectedPeriodLabel')} {renderMessage(history.error.message)}
      {data && tr('analytics.lastUpdated', { value: local(data.as_of, data.timezone, { timeStyle: 'short' }) })}</div>}
    {live.error && <div role="alert" className="notice danger">{tr('analytics.now')} {renderMessage(live.error.message)}
      {live.data && tr('analytics.lastUpdated', { value: local(live.data.as_of, live.data.timezone, { timeStyle: 'short' }) })}</div>}
    <div className="metrics">
      <article className="panel"><p>{tr('analytics.ordersPlacedLabel')}</p><strong>{summary ? num(summary.created_count) : '—'}</strong></article>
      <article className="panel"><p title={tr('analytics.includesDeliveryPaymentIsNotVerified')}>{tr('analytics.completedOrderTotal')}</p>
        <strong>{summary ? rupees(summary.completed_amount) : '—'}</strong>
        {summary && <p>{tr('navigation.dishes')} {rupees(summary.items_amount)} {tr('analytics.delivery')} {rupees(summary.delivery_amount)}</p>}
      </article>
      <article className="panel"><p>{tr('analytics.averageOrderValue')}</p><strong>{average(summary?.average_check ?? null)}</strong>
        {summary && <p>{tr('analytics.completedOrders')} {num(summary.completed_count)}</p>}</article>
      <Link to="/orders?active_only=true" className="panel"><p>{tr('analytics.activeOrdersNow')}</p>
        <strong>{active === undefined ? '—' : num(active)} <ArrowRight /></strong></Link>
    </div>
    {history.isPending && <p role="status">{tr('analytics.loadingAnalytics')}</p>}
    {data && <HistoryPanels key={JSON.stringify(range)} data={data} />}
    <div className="line period-label"><h2>{tr('analytics.nowLabel')}</h2>
      {live.data && <span>{live.data.timezone} · {local(live.data.as_of, live.data.timezone, { timeStyle: 'medium' })}</span>}
    </div>
    {restaurant && <p>{restaurant.name} {tr('analytics.deliveryLabel')} {restaurant.settings.delivery_enabled ? tr('analytics.enabled') : tr('analytics.disabled')} {tr('analytics.dineIn')} {restaurant.settings.dine_in_enabled ? tr('analytics.enabledLabel') : tr('analytics.disabledLabel')}</p>}
    {live.isPending && <p role="status">{tr('analytics.loadingLiveData')}</p>}
    {live.data && <Operations data={live.data} />}
  </div>
}
