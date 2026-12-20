import { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { BottomSheet, Button, IconButton, Notice } from '../../components/ui'
import { backButton } from '../auth/telegram'
import type { Account } from '../auth/Access'
import { rubles } from '../catalog/model'
import {
  cancelOrder, clock, date, denied, fulfillment, interval, message, orderPath, progress, seconds, states,
  type History, type Order, type Status,
} from './model'

function StatusCard({ order }: { order: Order }) {
  const { status, fulfillment_type: mode } = order
  const stage = progress(mode, status)
  return <section className="order-card tracking">
    <time dateTime={order.created_at}>{date(order.created_at)}</time>
    <h2 className={status}>{states[status]}</h2>
    {stage && <>
      <div className="segments" role="img" aria-label={'Этап ' + stage.current + ' из ' + stage.steps.length}>
        {stage.steps.map((step, index) => <span key={step} className={index < stage.current ? 'filled' : ''} />)}
      </div>
      <small>Этап {stage.current} из {stage.steps.length} · {fulfillment(mode)}</small>
    </>}
    {status === 'CANCELLED' && order.cancellation_reason && <p>{order.cancellation_reason}</p>}
    {status === 'REJECTED' && order.rejection_reason && <p>{order.rejection_reason}</p>}
  </section>
}

export function Contents({ order }: { order: Order }) {
  const delivery = order.fulfillment_type === 'DELIVERY'
  return <>
    <section className="order-card receiving">
      <h3>{fulfillment(order.fulfillment_type)}</h3>
      {delivery && order.delivery_address && <p>{order.delivery_address}</p>}
      {!delivery && order.table_number && <p>Стол · {order.table_number}</p>}
      {order.customer_phone && <p>{order.customer_phone}</p>}
      {delivery && order.courier_comment && <p><small>Курьеру</small>{order.courier_comment}</p>}
      {order.customer_comment && <p><small>К заказу</small>{order.customer_comment}</p>}
    </section>
    <section className="order-card">
      <h3>Состав заказа</h3>
      {order.items.map(row => <div key={row.id} className="order-line">
        <div className="split"><span>{row.product_name}</span><strong>{rubles(row.item_total)}</strong></div>
        {!!row.modifiers.length && <small>{row.modifiers.map(m => m.modifier_name).join(', ')}</small>}
        <small>{row.quantity} × {rubles(row.unit_total)}</small>
      </div>)}
      <div className="order-total">
        <div className="split">Блюда<span>{rubles(order.subtotal)}</span></div>
        {delivery && <div className="split">Доставка<span>{rubles(order.delivery_fee)}</span></div>}
        <strong className="split">Итого<span>{rubles(order.total)}</span></strong>
      </div>
    </section>
  </>
}

function Timeline({ user, id, status }: { user: Account; id: string; status: Status }) {
  const history = useQuery({
    queryKey: ['history', user.id, id], staleTime: 0,
    queryFn: ({ signal }) => user.client.authorized<History>('get', orderPath(id) + '/history', undefined, signal),
  })
  const { refetch } = history
  const previous = useRef(status)
  useEffect(() => {
    if (previous.current !== status) void refetch()
    previous.current = status
  }, [status, refetch])
  return <section className="order-card">
    <h3>История заказа</h3>
    {history.isPending && <Notice>Загружаем историю…</Notice>}
    {history.error && <Notice retry={() => refetch()}>{message(history.error)}</Notice>}
    {!denied(history.error) && <ol className="timeline">
      {history.data?.items.map((entry, index) => <li key={index}>
        {entry.new_status === 'NEW' ? 'Заказ оформлен' : states[entry.new_status]}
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
  const [notice, notify] = useState('')
  const [unverified, mark] = useState<number>()
  const detail = useQuery({
    queryKey: key, staleTime: 0, enabled: !busy,
    queryFn: ({ signal }) => user.client.authorized<Order>('get', orderPath(id), undefined, signal),
    refetchInterval: query => query.state.data && !denied(query.state.error) ? interval(query.state.data.status) : false,
    refetchIntervalInBackground: false,
  })
  const order = denied(detail.error) ? undefined : detail.data
  const { refetch } = detail
  const left = useRemaining(busy ? undefined : order, refetch)
  const status = order?.status
  const awaitingCheck = unverified === detail.dataUpdatedAt
  const feedback = unverified !== undefined && !awaitingCheck ? '' : notice
  const close = useCallback(() => { if (!sending.current) show(false) }, [])
  const modal = confirm && !!order && (busy || !!left)
  useEffect(() => {
    if (!modal) return backButton(back)
  }, [modal, back])
  useEffect(() => {
    if (status) void cache.invalidateQueries({ queryKey: ['orders', user.id] })
  }, [cache, status, user.id])

  async function cancel() {
    if (sending.current || !order || !seconds(order, Date.now())) return
    sending.current = true
    wait(true)
    notify('')
    mark(undefined)
    try {
      await cache.cancelQueries({ queryKey: key })
      const result = await cancelOrder(user.client, id)
      cache.setQueryData(key, result.order)
      notify(result.notice)
      void cache.invalidateQueries({ queryKey: ['orders', user.id] })
    } catch (error) {
      mark(detail.dataUpdatedAt)
      notify('Не удалось проверить отмену. ' + message(error))
    } finally {
      sending.current = false
      wait(false)
      show(false)
    }
  }

  return <main className="orders pad">
    <header>
      <IconButton label="Назад" onClick={back}><ArrowLeft /></IconButton>
      <h2>Заказ{order && ' № ' + order.order_number}</h2>
    </header>
    {detail.isPending && <Notice>Загружаем заказ…</Notice>}
    {detail.error && <Notice retry={denied(detail.error) ? undefined : () => refetch()}>{message(detail.error)}</Notice>}
    {order && <>
      <StatusCard order={order} />
      {feedback && <p role="status" className="order-notice">{feedback}</p>}
      <Contents order={order} />
      <Timeline user={user} id={id} status={order.status} />
      {(busy || left > 0) && <div className="cancel-order">
        {!busy && <p>Отменить заказ можно ещё {clock(left)}</p>}
        <button disabled={busy || awaitingCheck || !!detail.error}
          onClick={() => show(true)}>Отменить заказ</button>
      </div>}
      {modal && <BottomSheet title="Отменить заказ?" close={close}>
        <p>После отмены восстановить заказ не получится.</p>
        <div className="cancel-actions">
          <Button disabled={busy || !left || !!detail.error} onClick={cancel}>{busy ? 'Отменяем…' : 'Отменить заказ'}</Button>
          <button disabled={busy} onClick={close}>Оставить заказ</button>
        </div>
      </BottomSheet>}
    </>}
  </main>
}
