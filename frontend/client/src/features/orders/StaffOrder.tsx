import '../../styles/orders.css'
import '../../styles/staff.css'
import { useCallback, useId, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { BottomSheet, Button, Notice } from '../../components/ui'
import { locale, tr, type Key } from '../../i18n'
import { LanguageContext, LanguageSwitch, useLanguage } from '../../i18n/Language'
import { Contents } from './OrderDetails'
import { denied, interval, states, type Status } from './model'
import { staffClient, type Detail, type StaffOrder } from './staff'

const labels: Partial<Record<Status, Key>> = {
  CONFIRMED: 'staff.CONFIRMED', PREPARING: 'staff.PREPARING', READY: 'staff.READY',
  OUT_FOR_DELIVERY: 'staff.OUT_FOR_DELIVERY', COMPLETED: 'staff.COMPLETED',
  CANCELLED: 'orders.cancel',
}

function Information({ order }: { order: StaffOrder }) {
  const { customer_phone: phone, delivery_latitude: lat, delivery_longitude: lon } = order
  const digits = phone.replace(/[^0-9]/g, '')
  const number = (phone.trim().startsWith('+') ? '+' : '') + digits
  const map = lat != null && lon != null
    ? 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(lat + ',' + lon) : undefined
  return <Contents order={order} contact={<>
    <p>{order.customer_name}</p>
    <p>{digits ? <a href={'tel:' + number}>{phone}</a> : phone}</p>
  </>} address={map && order.delivery_address
    ? <a href={map} target="_blank" rel="noopener noreferrer">{order.delivery_address}</a> : undefined} />
}

export default function StaffPage() {
  const language = useLanguage()
  const cache = useQueryClient()
  const key = ['staff-order', useId()]
  const [client] = useState(staffClient)
  const sending = useRef(false)
  const [busy, wait] = useState(false)
  const [blocked, block] = useState<Key>()
  const [notice, notify] = useState<Key>()
  const [cancelFrom, confirm] = useState<Status>()
  const [reason, setReason] = useState('')
  const close = useCallback(() => {
    if (!sending.current) {
      confirm(undefined)
      setReason('')
    }
  }, [])
  const query = useQuery<Detail>({
    queryKey: key, queryFn: ({ signal }) => client.read(signal),
    enabled: !busy && !blocked, retry: false, gcTime: 0, staleTime: 1500,
    refetchOnWindowFocus: 'always', refetchIntervalInBackground: false,
    refetchInterval: q => q.state.data && !denied(q.state.error) ? interval(q.state.data.order.status) : false,
  })
  const refusal = blocked ?? (denied(query.error)
    ? client.problem(query.error) === 'staff.expired' ? 'staff.expired' : 'staff.denied'
    : undefined)
  const data = refusal ? undefined : query.data
  const order = data?.order
  const date = new Intl.DateTimeFormat(locale(), {
    timeZone: data?.timezone, dateStyle: 'medium', timeStyle: 'short',
  })
  const cancelling = !!order && cancelFrom === order.status && order.allowed_transitions.includes('CANCELLED')
  const valid = reason.trim().length > 0 && [...reason.trim()].length <= 500

  async function change(status: Status) {
    if (sending.current || !order || query.error || !order.allowed_transitions.includes(status)) return
    if (status === 'CANCELLED' && (!cancelling || !valid)) return
    sending.current = true
    wait(true)
    notify(undefined)
    try {
      await cache.cancelQueries({ queryKey: key })
      const updated: Detail = await client.change(order.status, status, reason.trim())
      cache.setQueryData(key, updated)
    } catch (error) {
      if (client.refused(error)) {
        block(client.problem(error))
        cache.removeQueries({ queryKey: key })
      } else {
        notify(client.problem(error))
        await query.refetch()
      }
    } finally {
      sending.current = false
      wait(false)
      close()
    }
  }

  return <LanguageContext.Provider value={language}>
    <main className="orders pad staff-order">
      <header><h2>{order ? tr('orders.number', { number: order.order_number }) : tr('orders.title')}</h2>
        <LanguageSwitch /></header>
      {refusal ? <Notice>{tr(refusal)}</Notice>
        : query.isPending ? <Notice>{tr('orders.loading')}</Notice>
        : query.error && <Notice retry={() => query.refetch()}>{tr('orders.error')}</Notice>}
      {order && data && <>
        <section className="order-card tracking">
          <time dateTime={order.created_at}>{date.format(new Date(order.created_at))}</time>
          <h2 className={order.status}>{states[order.status]}</h2>
          {notice && <p role="status" className="order-notice">{tr(notice)}</p>}
          {cancelFrom && !cancelling && !busy && <p role="status">{tr('staff.changed')}</p>}
          <div className="staff-actions">
            {order.allowed_transitions.map(status => {
              const label = labels[status]
              if (!label) return null
              return status === 'CANCELLED'
                ? <button key={status} disabled={busy || !!query.error} onClick={() => confirm(order.status)}>{tr(label)}</button>
                : <Button key={status} disabled={busy || !!query.error} onClick={() => void change(status)}>
                    {tr(busy ? 'common.saving' : label)}
                  </Button>
            })}
          </div>
        </section>
        <Information order={order} />
        <section className="order-card">
          <h3>{tr('orders.history')}</h3>
          <ol className="timeline">{data.history.map((entry, index) => <li key={index}>
            {entry.new_status === 'NEW' ? tr('checkout.success') : states[entry.new_status]}
            <time dateTime={entry.created_at}>{date.format(new Date(entry.created_at))} · {entry.actor_name || tr(`staff.${entry.source}`)}</time>
            {entry.comment && <p>{entry.comment}</p>}
          </li>)}</ol>
        </section>
        {cancelling && <BottomSheet title={tr('orders.question')} close={close}>
          <div className="order-card">
            <label>{tr('staff.reason')}
              <textarea rows={3} required value={reason} disabled={busy} onChange={event => setReason(event.target.value)} />
            </label>
            {reason && !valid && <p role="alert">{tr('staff.invalid')}</p>}
            <div className="cancel-actions">
              <Button disabled={!valid || busy || !!query.error} onClick={() => void change('CANCELLED')}>
                {tr(busy ? 'orders.cancelling' : 'orders.cancel')}
              </Button>
              <button disabled={busy} onClick={close}>{tr('orders.keep')}</button>
            </div>
          </div>
        </BottomSheet>}
      </>}
    </main>
  </LanguageContext.Provider>
}
