import { useRestaurant } from '@/hooks/useRestaurant'
import { tr, msg, renderMessage, num } from '@/i18n'
import { ApiError } from '@/api/http'
import { discard, useDraft } from '@/hooks/useDraft'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { get, guardSession, patch } from '@/features/auth/session'
import { Button, Modal } from '@/components/ui'
import { State } from '@/components/State'
import { date, rupees } from '@/utils'
import { methods, statuses, type Order, type Detail, type Status, type HistoryEntry } from './types'
import { actions, exclusive, failure, polling, refreshOrder, terminal, statusRequest } from './management'

export function Badge({ status }: Pick<Order, 'status'>) {
  const [label, tone] = statuses[status]
  return <span className={'badge ' + tone}>{tr(label)}</span>
}


const sources = { ADMIN: 'orders.administrator', CUSTOMER: 'orders.customer', SYSTEM: 'orders.system' } as const

function History({ id, zone, status }: { id: string; zone: string | undefined; status: Status }) {
  const { data, error, refetch } = useQuery({
    queryKey: ['history', id, status], staleTime: Infinity, gcTime: 0,
    queryFn: ({ signal }) => get<{ items: HistoryEntry[] }>('/orders/' + id + '/history', signal),
  })
  return <section>
    <h2>{tr('orders.statusHistory')}</h2>
    {!data ? <State error={error} retry={refetch} /> : <>
      {error && <p role="alert">{tr('orders.theHistoryMayBeOutOf')}</p>}
      <ol className="timeline">{data.items.map((entry, index) =>
        <li key={index}>
          <div className="flex flex-wrap items-center gap-2">
            {entry.previous_status && <span>{tr(statuses[entry.previous_status][0])} →</span>}
            <Badge status={entry.new_status} />
          </div>
          <p>{date(entry.created_at, zone)} · {tr(sources[entry.source])}</p>
          {entry.actor_telegram_id && <p>Telegram · {entry.actor_telegram_name} · ID {entry.actor_telegram_id}</p>}
          {entry.actor_user_id && <p>ID · {entry.actor_user_id}</p>}
          {entry.comment && <div>{entry.comment}</div>}
        </li>)}</ol>
    </>}
  </section>
}

export function OrderDetails({ order, close, readOnly = false }: {
  order: Pick<Order, 'id' | 'order_number'>; close: () => void; readOnly?: boolean
}) {
  const zone = useRestaurant().data?.timezone
  const client = useQueryClient()
  const [guard] = useState(exclusive)
  const [busy, setBusy] = useState(false)
  const [target, setTarget] = useState<'CANCELLED' | 'REJECTED'>()
  const [reason, setReason] = useState('')
  const [notice, notify] = useState<{ text: string; error: boolean }>()
  const { data, error, refetch } = useQuery<Detail>({
    ...polling, queryKey: ['order', order.id], gcTime: 0,
    refetchInterval: query => query.state.data && terminal(query.state.data.status) ? false : 15000,
    refetchOnWindowFocus: query => !query.state.data || !terminal(query.state.data.status),
    queryFn: ({ signal }) => get<Detail>('/orders/' + order.id, signal),
  })
  useDraft(!!reason, busy)
  const available = readOnly ? [] : actions(data?.allowed_transitions ?? [])
  const cancelling = target === 'CANCELLED'
  const permitted = available.some(action => action.status === target)
  const message = notice && <div className={'notice ' + (notice.error ? 'danger' : 'success')}
    role={notice.error ? 'alert' : 'status'}>{renderMessage(notice.text)}</div>

  function change(status: Status) {
    return guard(async () => {
      if (error || !data?.allowed_transitions.includes(status)) return
      let request
      try { request = statusRequest(order.id, status, reason) }
      catch (err) { notify({ text: failure(err), error: true }); return }

      let confirmed: Detail | undefined
      setBusy(true)
      notify(undefined)
      try {
        const verify = guardSession()
        const updated = await patch<Detail>(request.path, request.body)
        await client.cancelQueries({ queryKey: ['order', order.id] })
        verify()
        client.setQueriesData({ queryKey: ['order', order.id], exact: true }, updated)
        confirmed = updated
        setTarget(undefined)
        setReason('')
        notify({ text: msg('orders.updated', { status: updated.status }), error: false })
      } catch (err) {
        notify({ text: err instanceof ApiError ? failure(err) : 'orders.couldNotChangeTheStatusCheck', error: true })
      } finally {
        await refreshOrder(client, order.id, confirmed)
        setBusy(false)
      }
    })
  }

  return <Modal title={tr('orders.order', { value: order.order_number })} close={() => { if (!busy && discard(!!reason)) close() }}>
    {!data ? <State error={error} retry={refetch} /> :
      <div className="details">
        <div className="line"><Badge status={data.status} />{date(data.created_at, zone)}</div>
        {message}
        {error && <button className="link" role="alert" onClick={() => refetch()}>
          {tr('orders.statusNotConfirmedRefreshOrder')}
        </button>}
        {available.length > 0 && <div className="flex flex-wrap gap-2">
          {available.map(({ status, label }) => <Button key={status} disabled={busy || !!error}
            className={status === 'REJECTED' || status === 'CANCELLED' ? 'outline-btn reject' : ''}
            onClick={() => {
              if (status === 'REJECTED' || status === 'CANCELLED') { notify(undefined); setTarget(status) }
              else void change(status)
            }}>{label}</Button>)}
        </div>}
        {target && <Modal title={tr(cancelling ? 'orders.cancelQuestion' : 'orders.rejectOrder')} close={() => {
          if (!busy && discard(!!reason)) { setTarget(undefined); setReason(''); notify(undefined) }
        }}>
          <form className="details" onSubmit={event => { event.preventDefault(); void change(target) }}>
            <label htmlFor="reason">{tr(cancelling ? 'orders.cancelPrompt' : 'orders.reasonForRejectionUpTo500')}</label>
            <textarea className="field" id="reason" required disabled={busy || !permitted} value={reason}
              onChange={event => setReason(event.target.value)} />
            {message}
            {error && <p role="alert">{tr('orders.couldNotVerifyTheStatusClose')}</p>}
            {!permitted && <p role="alert">{tr(cancelling ? 'orders.cancelUnavailable' : 'orders.theStatusHasChangedThisOrder')}</p>}
            <Button className="confirm-reject" disabled={busy || !!error || !permitted || !reason.trim()}>
              {tr(cancelling ? 'orders.confirmCancellation' : 'orders.confirmRejection')}
            </Button>
          </form>
        </Modal>}
        <div><h3>{data.customer_name}</h3>{data.customer_phone}</div>
        <div><h3>{tr(methods[data.fulfillment_type])}</h3>
          {data.fulfillment_type === 'DELIVERY' ? data.delivery_address : data.table_number && tr('orders.table', { value: data.table_number })}
          {data.delivery_area_name && <p>{tr('area.label')} · {data.delivery_area_name}</p>}
          {data.delivery_latitude != null && data.delivery_longitude != null &&
            <p>{data.delivery_latitude}, {data.delivery_longitude}</p>}</div>
        <p>{tr('orders.updatedLabel')} {date(data.updated_at, zone)}
          {data.can_cancel && tr('orders.customerCanCancelUntil', { value: date(data.cancellation_deadline_at, zone) })}
          {data.cancelled_at && tr('orders.cancelled', { value: date(data.cancelled_at, zone) })}</p>
        {data.customer_comment && <p>{tr('orders.customerNote')} {data.customer_comment}</p>}
        {data.courier_comment && <p>{tr('orders.courierNote')} {data.courier_comment}</p>}
        {data.cancellation_reason && <p>{tr('orders.cancellationReason')} {data.cancellation_reason}</p>}
        {data.rejection_reason && <p>{tr('orders.rejectionReason')} {data.rejection_reason}</p>}
        <section>
          {data.items.map(item => <article key={item.id}>
            <div className="line"><b>{item.product_name}</b><b>{rupees(item.item_total)}</b></div>
            <p>{tr('orders.dish')} {rupees(item.product_price)} {tr('orders.extras')} {rupees(item.modifiers_total)}</p>
            <p>{num(item.quantity)} × {rupees(item.unit_total)}</p>
            {item.modifiers.map(mod => <p key={mod.id}>
              {mod.modifier_group_name} · {mod.modifier_name} (+{rupees(mod.price_delta)})
            </p>)}
          </article>)}
        </section>
        <div className="line">{tr('orders.dishesAndExtras')}<span>{rupees(data.subtotal)}</span></div>
        {data.fulfillment_type === 'DELIVERY' && <div className="line">{tr('method.DELIVERY')}<span>{rupees(data.delivery_fee)}</span></div>}

        <h2 className="line">{tr('orders.total')} {data.currency}<span>{rupees(data.total)}</span></h2>
        <History id={order.id} zone={zone} status={data.status} />
      </div>}
  </Modal>
}
