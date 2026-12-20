import { ApiError } from '@/api/http'
import { discard, useDraft } from '@/hooks/useDraft'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { get, guardSession, patch } from '@/features/auth/session'
import { Button, Modal } from '@/components/ui'
import { State } from '@/components/State'
import { date, rubles } from '@/utils'
import { methods, statuses, type Order, type Detail, type Status, type HistoryEntry } from './types'
import { actions, exclusive, failure, polling, refreshOrder, statusRequest } from './management'

export function Badge({ status }: Pick<Order, 'status'>) {
  const [label, tone] = statuses[status]
  return <span className={'badge ' + tone}>{label}</span>
}


const sources = { ADMIN: 'Администратор', CUSTOMER: 'Клиент', SYSTEM: 'Система' }

function History({ id }: { id: string }) {
  const { data, error, refetch } = useQuery({
    ...polling, queryKey: ['history', id],
    queryFn: ({ signal }) => get<{ items: HistoryEntry[] }>('/orders/' + id + '/history', signal),
  })
  return <section>
    <h2>История статусов</h2>
    {!data ? <State error={error} retry={refetch} /> : <>
      {error && <p role="alert">История может быть неактуальна.</p>}
      <ol className="timeline">{data.items.map((entry, index) =>
        <li key={index}>
          <div className="flex flex-wrap items-center gap-2">
            {entry.previous_status && <span>{statuses[entry.previous_status][0]} →</span>}
            <Badge status={entry.new_status} />
          </div>
          <p>{date(entry.created_at)} · {sources[entry.source]}</p>
          {entry.actor_user_id && <p>ID · {entry.actor_user_id}</p>}
          {entry.comment && <div>{entry.comment}</div>}
        </li>)}</ol>
    </>}
  </section>
}

export function OrderDetails({ order, close, readOnly = false }: {
  order: Pick<Order, 'id' | 'order_number'>; close: () => void; readOnly?: boolean
}) {
  const client = useQueryClient()
  const [guard] = useState(exclusive)
  const [busy, setBusy] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [notice, notify] = useState<{ text: string; error: boolean }>()
  const { data, error, refetch } = useQuery({
    ...polling, queryKey: ['order', order.id],
    queryFn: ({ signal }) => get<Detail>('/orders/' + order.id, signal),
  })
  useDraft(!!reason, busy)
  const available = readOnly ? [] : actions(data?.allowed_transitions ?? [])
  const canReject = available.some(action => action.status === 'REJECTED')
  const message = notice && <div className={'notice ' + (notice.error ? 'danger' : 'success')}
    role={notice.error ? 'alert' : 'status'}>{notice.text}</div>

  function change(status: Status) {
    return guard(async () => {
      if (error || !data?.allowed_transitions.includes(status)) return
      let request
      try { request = statusRequest(order.id, status, reason) }
      catch (err) { notify({ text: failure(err), error: true }); return }

      setBusy(true)
      notify(undefined)
      try {
        const verify = guardSession()
        const updated = await patch<Detail>(request.path, request.body)
        await client.cancelQueries({ queryKey: ['order', order.id] })
        verify()
        client.setQueriesData({ queryKey: ['order', order.id], exact: true }, updated)
        setRejecting(false)
        setReason('')
        notify({ text: 'Статус заказа обновлён · ' + statuses[updated.status][0], error: false })
      } catch (err) {
        notify({ text: err instanceof ApiError ? failure(err) : 'Не удалось изменить статус. Проверьте заказ.', error: true })
      } finally {
        await refreshOrder(client, order.id)
        setBusy(false)
      }
    })
  }

  return <Modal title={'Заказ № ' + order.order_number} close={() => { if (!busy && discard(!!reason)) close() }}>
    {!data ? <State error={error} retry={refetch} /> :
      <div className="details">
        <div className="line"><Badge status={data.status} />{date(data.created_at)}</div>
        {message}
        {error && <button className="link" role="alert" onClick={() => refetch()}>
          Статус не подтверждён. Обновить карточку
        </button>}
        {available.length > 0 && <div className="flex flex-wrap gap-2">
          {available.map(({ status, label }) => <Button key={status} disabled={busy || !!error}
            className={status === 'REJECTED' ? 'outline-btn reject' : ''}
            onClick={() => {
              if (status === 'REJECTED') { notify(undefined); setRejecting(true) }
              else void change(status)
            }}>{label}</Button>)}
        </div>}
        {rejecting && (canReject || !!reason) && <Modal title="Отклонить заказ?" close={() => {
          if (!busy && discard(!!reason)) { setRejecting(false); setReason(''); notify(undefined) }
        }}>
          <form className="details" onSubmit={event => { event.preventDefault(); void change('REJECTED') }}>
            <label htmlFor="reason">Причина отклонения · до 500 символов</label>
            <textarea className="field" id="reason" required disabled={busy} value={reason}
              onChange={event => setReason(event.target.value)} />
            {message}
            {error && <p role="alert">Не удалось проверить статус. Закройте окно и обновите заказ.</p>}
            {!canReject && <p role="alert">Статус изменился. Отклонить этот заказ уже нельзя.</p>}
            <Button className="confirm-reject" disabled={busy || !!error || !canReject}>Подтвердить отклонение</Button>
          </form>
        </Modal>}
        <div><h3>{data.customer_name}</h3>{data.customer_phone}</div>
        <div><h3>{methods[data.fulfillment_type]}</h3>
          {data.fulfillment_type === 'DELIVERY' ? data.delivery_address : data.table_number && 'Стол № ' + data.table_number}
          {data.delivery_latitude != null && data.delivery_longitude != null &&
            <p>{data.delivery_latitude}, {data.delivery_longitude}</p>}</div>
        <p>Обновлён {date(data.updated_at)}
          {data.can_cancel && ' · Клиент может отменить до ' + date(data.cancellation_deadline_at)}
          {data.cancelled_at && ' · Отменён ' + date(data.cancelled_at)}</p>
        {data.customer_comment && <p>Комментарий клиента · {data.customer_comment}</p>}
        {data.courier_comment && <p>Курьеру · {data.courier_comment}</p>}
        {data.cancellation_reason && <p>Причина отмены · {data.cancellation_reason}</p>}
        {data.rejection_reason && <p>Причина отклонения · {data.rejection_reason}</p>}
        <section>
          {data.items.map(item => <article key={item.id}>
            <div className="line"><b>{item.product_name}</b><b>{rubles(item.item_total)}</b></div>
            <p>Блюдо {rubles(item.product_price)} · Добавки {rubles(item.modifiers_total)}</p>
            <p>{item.quantity} × {rubles(item.unit_total)}</p>
            {item.modifiers.map(mod => <p key={mod.id}>
              {mod.modifier_group_name} · {mod.modifier_name} (+{rubles(mod.price_delta)})
            </p>)}
          </article>)}
        </section>
        <div className="line">Блюда и добавки<span>{rubles(data.subtotal)}</span></div>
        {data.fulfillment_type === 'DELIVERY' && <div className="line">Доставка<span>{rubles(data.delivery_fee)}</span></div>}

        <h2 className="line">Итого · {data.currency}<span>{rubles(data.total)}</span></h2>
        <History id={order.id} />
      </div>}
  </Modal>
}
