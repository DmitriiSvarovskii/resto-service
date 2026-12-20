
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, RefreshCw } from 'lucide-react'
import { Button, Input } from '@/components/ui'
import { get } from '@/features/auth/session'
import { Badge, OrderDetails } from '@/features/orders/Details'
import { methods, statuses, type Status } from '@/features/orders/types'
import { useRestaurant } from '@/hooks/useRestaurant'
import { rubles } from '@/utils'
import { Chart } from '@/features/analytics/Chart'
import { average, interval, liveOptions, local, midnightDelay, periodKey, presets, validRange,
  type Live, type Period, type Range, type Recent } from '@/features/analytics/model'
import '@/features/analytics/overview.css'

function Picker({ range, apply }: { range: Range; apply: (next: Range) => void }) {
  const [kind, pick] = useState(range.period)
  const [from, start] = useState(range.date_from ?? '')
  const [to, end] = useState(range.date_to ?? '')
  return <form className="period-picker" onSubmit={event => {
    event.preventDefault()
    if (validRange(from, to)) apply({ period: 'custom', date_from: from, date_to: to })
  }}>
    <select className="field" aria-label="Период аналитики" value={kind} onChange={event => {
      const period = event.target.value as Range['period']
      pick(period)
      if (period !== 'custom') apply({ period })
    }}>
      {Object.entries(presets).map(([id, name]) => <option value={id} key={id}>{name}</option>)}
    </select>
    {kind === 'custom' && <>
      <Input type="date" aria-label="С" value={from} onChange={event => start(event.target.value)} />
      <Input type="date" aria-label="По" value={to} onChange={event => end(event.target.value)} />
      <Button type="submit" disabled={!validRange(from, to)}>Применить</Button>
      {!validRange(from, to) && <p>Выберите от 1 до 92 дней</p>}
    </>}
  </form>
}

export function HistoryPanels({ data }: { data: Period }) {
  const total = data.summary.created_count
  return <>
    <div className="analytics-pair"><Chart data={data} /><Chart data={data} money /></div>
    <div className="analytics-pair">
      <section className="panel stats-panel">
        <h2>Статусы заказов</h2><p>Текущий статус созданных за период</p>
        {!total ? <p>Заказов нет</p> : (Object.keys(statuses) as Status[]).map(status => {
          const count = data.status_counts[status]
          return <div key={status} className="status-bar">
            <Badge status={status} /><div className="track"><div className={statuses[status][1]}
              style={{ width: count * 100 / total + '%' }} /></div><b>{count}</b>
          </div>
        })}
      </section>
      <section className="panel stats-panel"><h2>Способы получения</h2><p>Созданные за период</p>
        {!total ? <p>Заказов нет</p> : (Object.keys(methods) as (keyof typeof methods)[]).map(key => {
          const item = data.fulfillment[key]
          return <div className="method-bar" key={key}>
            <div className="line"><b>{methods[key]}</b>{item.count} · {item.percent?.replace('.', ',')}%</div>
            <div className="track"><div className={key === 'DELIVERY' ? 'primary' : 'success'}
              style={{ width: (item.percent ?? '0') + '%' }} /></div>
          </div>
        })}
      </section>
    </div>
    <section className="panel stats-panel">
      <h2>Популярные блюда</h2><p>Завершённые заказы · с добавками, без доставки</p>
      {!data.top_products.length && <p>Проданных блюд нет</p>}
      {data.top_products.map(product => <div key={product.product_id} className="top-dish">
        <div><b>{product.snapshot_name}</b>
          {product.current_name && product.current_name !== product.snapshot_name && <p>Сейчас — {product.current_name}</p>}
          {product.is_active === false && <span className="badge warning">Неактивно</span>}</div>
        <span>{product.units} шт.</span><b>{rubles(product.amount)}</b>
      </div>)}
    </section>
  </>
}

export function Operations({ data }: { data: Live }) {
  const [order, select] = useState<Recent>()
  return <>
    <section className="panel">
      <header className="panel-head"><h2>Последние заказы</h2><Link to="/orders">Все заказы <ArrowRight /></Link></header>
      {!data.recent_orders.length && <p className="stats-panel">Заказов пока нет</p>}
      {data.recent_orders.map(item => <button key={item.id} className="recent-row" onClick={() => select(item)}>
        <b>№ {item.order_number}</b>
        <span>{local(item.created_at, data.timezone, { dateStyle: 'short', timeStyle: 'short' })}</span>
        <span>{methods[item.fulfillment_type]}</span><Badge status={item.status} /><b>{rubles(item.total)}</b>
      </button>)}
    </section>
    <section className="panel stats-panel"><h2>Стоп-лист</h2>
      <div className="analytics-pair">
        {(['products', 'modifiers'] as const).map(key => <div key={key}>
          <Link className="line link" to={key === 'products' ? '/products?is_active=true&is_available=false' : '/modifiers'}>
            {key === 'products' ? 'Блюда' : 'Модификаторы'} · {data.stop_list[key].count}<ArrowRight />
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
    ...liveOptions, queryFn: ({ signal }) => get<Live>('/analytics/live', signal),
  })
  const history = useQuery<Period>({
    enabled: !!restaurant || !restaurantQuery.isPending,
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
  const formatDay = (day: string) => day.split('-').reverse().join('.')
  return <div className="overview">
    <div className="line dashboard-controls">
      <Picker range={range} apply={apply} />
      <Button className="outline-btn" disabled={live.isFetching || history.isFetching}
        onClick={() => { live.refetch(); history.refetch() }}><RefreshCw />Обновить</Button>
    </div>
    <div className="line period-label">
      <b>За период{showPreset && ' · ' + presets[range.period]}{data && ' · ' + formatDay(data.period.date_from) +
        (data.period.date_to === data.period.date_from ? '' : ' — ' + formatDay(data.period.date_to))}</b>
      <span>{data?.timezone ?? restaurant?.timezone}
        {data && (interval(data) ? ' · по ' + local(data.as_of, data.timezone, { timeStyle: 'short' }) : ' · полные дни')}
        {(history.isFetching || live.isFetching) && ' · обновляем…'}</span>
    </div>
    {history.error && <div role="alert" className="notice danger">За период · {history.error.message}
      {data && ' Последнее обновление: ' + local(data.as_of, data.timezone, { timeStyle: 'short' })}</div>}
    {live.error && <div role="alert" className="notice danger">Сейчас · {live.error.message}
      {live.data && ' Последнее обновление: ' + local(live.data.as_of, live.data.timezone, { timeStyle: 'short' })}</div>}
    <div className="metrics">
      <article className="panel"><p>Создано заказов</p><strong>{summary?.created_count ?? '—'}</strong></article>
      <article className="panel"><p title="С доставкой, без подтверждения оплаты">Сумма завершённых заказов</p>
        <strong>{summary ? rubles(summary.completed_amount) : '—'}</strong>
        {summary && <p>Блюда {rubles(summary.items_amount)} · Доставка {rubles(summary.delivery_amount)}</p>}
      </article>
      <article className="panel"><p>Средний чек</p><strong>{average(summary?.average_check ?? null)}</strong>
        {summary && <p>Завершено заказов: {summary.completed_count}</p>}</article>
      <Link to="/orders?active_only=true" className="panel"><p>Активные заказы · сейчас</p>
        <strong>{active ?? '—'} <ArrowRight /></strong></Link>
    </div>
    {history.isPending && <p role="status">Загрузка аналитики…</p>}
    {data && <HistoryPanels key={JSON.stringify(range)} data={data} />}
    <div className="line period-label"><h2>Сейчас</h2>
      {live.data && <span>{live.data.timezone} · {local(live.data.as_of, live.data.timezone, { timeStyle: 'medium' })}</span>}
    </div>
    {restaurant && <p>{restaurant.name} · Доставка · {restaurant.settings.delivery_enabled ? 'включена' : 'выключена'} · В заведении · {restaurant.settings.dine_in_enabled ? 'включено' : 'выключено'}</p>}
    {live.isPending && <p role="status">Загрузка текущих данных…</p>}
    {live.data && <Operations data={live.data} />}
  </div>
}
