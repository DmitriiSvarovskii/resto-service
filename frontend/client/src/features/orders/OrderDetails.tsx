import { currentLanguage, tr, num } from '../../i18n'
import { LanguageSwitch } from '../../i18n/Language'
import { memo, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useQuery, useQueryClient, type InfiniteData } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { BottomSheet, Button, IconButton, Notice } from '../../components/ui'
import { backButton } from '../auth/telegram'
import type { Account } from '../auth/Access'
import { rupees } from '../catalog/model'
import {
  cancelOrder, clock, date, denied, fulfillment, interval, message, orderPath, progress, seconds, states,
  type History, type Order, type Page, type Status,
} from './model'

function StatusCard({ order }: { order: Order }) {
  const { status, fulfillment_type: mode } = order
  const stage = progress(mode, status)
  return <section className="order-card tracking">
    <time dateTime={order.created_at}>{date(order.created_at)}</time>
    <h2 className={status}>{states[status] ?? tr('orders.unknown')}</h2>
    {stage && <>
      <div className="segments" role="img" aria-label={tr('orders.stage', { current: num(stage.current), total: num(stage.steps.length) })}>
        {stage.steps.map((step, index) => <span key={step} className={index < stage.current ? 'filled' : ''} />)}
      </div>
      <small>{tr('orders.stage', { current: num(stage.current), total: num(stage.steps.length) })} · {fulfillment(mode)}</small>
    </>}
    {status === 'CANCELLED' && order.cancellation_reason && <p>{tr('orders.cancellationReason', { reason: order.cancellation_reason })}</p>}
    {status === 'REJECTED' && order.rejection_reason && <p>{order.rejection_reason}</p>}
  </section>
}

export function Contents({ order, contact, address }: {
  order: Order; contact?: ReactNode; address?: ReactNode
}) {
  const delivery = order.fulfillment_type === 'DELIVERY'
  return <>
    <section className="order-card receiving">
      <h3>{fulfillment(order.fulfillment_type)}</h3>
      {delivery && order.delivery_area_name && <p>{tr('area.label')} · {order.delivery_area_name}</p>}
      {delivery && order.delivery_address && <p>{address ?? order.delivery_address}</p>}
      {!delivery && order.table_number && <p>{tr('orders.table', { table: order.table_number })}</p>}
      {contact ?? (order.customer_phone && <p>{order.customer_phone}</p>)}
      {delivery && order.courier_comment && <p><small>{tr('orders.courier')}</small>{order.courier_comment}</p>}
      {order.customer_comment && <p><small>{tr('orders.notes')}</small>{order.customer_comment}</p>}
    </section>
    <section className="order-card">
      <h3>{tr('orders.items')}</h3>
      {order.items.map(row => <div key={row.id} className="order-line">
        <div className="split"><span>{row.product_name}</span><strong>{rupees(row.item_total)}</strong></div>
        {!!row.modifiers.length && <small>{row.modifiers.map(m => m.modifier_name).join(', ')}</small>}
        <small>{num(row.quantity)} × {rupees(row.unit_total)}</small>
      </div>)}
      <div className="order-total">
        <div className="split">{tr('common.food')}<span>{rupees(order.subtotal)}</span></div>
        {delivery && <div className="split">{tr('common.delivery')}<span>{rupees(order.delivery_fee)}</span></div>}
        <strong className="split">{tr('common.total')}<span>{rupees(order.total)}</span></strong>
      </div>
    </section>
  </>
}

// Countdown ticks must not rebuild every product and modifier in the order.
const OrderContents = memo(function OrderContents({ order }: { order: Order; language: string }) {
  return <Contents order={order} />
})

function Timeline({ user, id, status }: { user: Account; id: string; status: Status }) {
  const history = useQuery({
    queryKey: ['history', user.id, id, status], staleTime: Infinity, gcTime: 0,
    queryFn: ({ signal }) => user.client.authorized<History>('get', orderPath(id) + '/history', undefined, signal),
  })
  const { refetch } = history
  return <section className="order-card">
    <h3>{tr('orders.history')}</h3>
    {history.isPending && <Notice>{tr('orders.historyLoading')}</Notice>}
    {history.error && <Notice retry={() => refetch()}>{message(history.error)}</Notice>}
    {!denied(history.error) && <ol className="timeline">
      {history.data?.items.map((entry, index) => <li key={index}>
        {entry.new_status === 'NEW' ? tr('checkout.success') : states[entry.new_status] ?? tr('orders.unknown')}
        <time dateTime={entry.created_at}>{date(entry.created_at)}</time>
      </li>)}
    </ol>}
  </section>
}

function useRemaining(order: Order | undefined, refresh: () => void) {
  const [now, update] = useState(Date.now)
  const deadline = order?.cancellation_deadline_at
  const eligible = order?.can_cancel && (order.status === 'NEW' || order.status === 'CONFIRMED')
  useEffect(() => {
    if (!eligible || !deadline) return
    let timer: number | undefined
    function tick() {
      window.clearTimeout(timer)
      if (document.hidden) return
      const time = Date.now()
      update(time)
      const left = Date.parse(deadline!) - time
      if (left > 0) timer = window.setTimeout(tick, Math.min(1000, left))
      else refresh()
    }
    tick()
    document.addEventListener('visibilitychange', tick)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [deadline, eligible, refresh])
  return order ? seconds(order, now) : 0
}

export function OrderDetails({ user, id, back }: { user: Account; id: string; back: () => void }) {
  const cache = useQueryClient()
  const key = ['order', user.id, id]
  const [confirm, show] = useState(false)
  const [busy, wait] = useState(false)
  const sending = useRef(false)
  const [notice, notify] = useState<{ error: unknown; unverified?: boolean }>()
  const [unverified, mark] = useState<number>()
  const detail = useQuery<Order>({
    queryKey: key, gcTime: 0, enabled: !busy,
    staleTime: query => query.state.data && !interval(query.state.data.status) ? Infinity : 0,
    queryFn: ({ signal }) => user.client.authorized<Order>('get', orderPath(id), undefined, signal),
    refetchInterval: query => query.state.data && !denied(query.state.error) ? interval(query.state.data.status) : false,
    refetchIntervalInBackground: false,
  })
  const order = denied(detail.error) ? undefined : detail.data
  const { refetch } = detail
  const checkDeadline = useCallback(() => { void refetch({ cancelRefetch: false }) }, [refetch])
  const left = useRemaining(busy ? undefined : order, checkDeadline)
  const status = order?.status
  const awaitingCheck = unverified === detail.dataUpdatedAt
  const feedback = !notice || (unverified !== undefined && !awaitingCheck) ? ''
    : notice.unverified ? tr('orders.verify', { reason: message(notice.error) }) : message(notice.error)
  const close = useCallback(() => { if (!sending.current) show(false) }, [])
  const modal = confirm && !!order && (busy || !!left)
  useEffect(() => {
    if (!modal) return backButton(back)
  }, [modal, back])
  useEffect(() => {
    if (!status) return
    cache.setQueriesData<InfiniteData<Page>>({ queryKey: ['orders', user.id], exact: true }, old =>
      old && { ...old, pages: old.pages.map(page =>
        page.items.some(row => row.id === id && row.status !== status)
          ? { ...page, items: page.items.map(row => row.id === id ? { ...row, status } : row) }
          : page) })
  }, [cache, id, status, user.id])

  async function cancel() {
    if (sending.current || !order || !seconds(order, Date.now())) return
    sending.current = true
    wait(true)
    notify(undefined)
    mark(undefined)
    try {
      await cache.cancelQueries({ queryKey: key })
      const result = await cancelOrder(user.client, id)
      cache.setQueryData(key, result.order)
      if ('error' in result && result.order.status !== 'CANCELLED') notify({ error: result.error })
    } catch (error) {
      mark(detail.dataUpdatedAt)
      notify({ error, unverified: true })
    } finally {
      sending.current = false
      wait(false)
      show(false)
    }
  }

  return <main className="orders pad">
    <header>
      <IconButton label={tr('common.back')} onClick={back}><ArrowLeft /></IconButton>
      <h2>{order ? tr('orders.number', { number: order.order_number }) : tr('orders.title')}</h2>
    <LanguageSwitch /></header>
    {detail.isPending && <Notice>{tr('orders.loading')}</Notice>}
    {detail.error && <Notice retry={denied(detail.error) ? undefined : () => refetch()}>{message(detail.error)}</Notice>}
    {order && <>
      <StatusCard order={order} />
      {feedback && <p role="status" className="order-notice">{feedback}</p>}
      <OrderContents order={order} language={currentLanguage()} />
      <Timeline user={user} id={id} status={order.status} />
      {(busy || left > 0) && <div className="cancel-order">
        {!busy && <p>{tr('orders.remaining', { time: clock(left) })}</p>}
        <button disabled={busy || awaitingCheck || !!detail.error}
          onClick={() => show(true)}>{tr('orders.cancel')}</button>
      </div>}
      {modal && <BottomSheet title={tr('orders.question')} close={close}>
        <p>{tr('orders.warning')}</p>
        <div className="cancel-actions">
          <Button disabled={busy || !left || !!detail.error} onClick={cancel}>{busy ? tr('orders.cancelling') : tr('orders.cancel')}</Button>
          <button disabled={busy} onClick={close}>{tr('orders.keep')}</button>
        </div>
      </BottomSheet>}
    </>}
  </main>
}
