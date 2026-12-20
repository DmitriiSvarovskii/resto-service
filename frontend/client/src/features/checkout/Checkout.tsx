import { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, MapPin } from 'lucide-react'
import { RequestError } from '../../api/client'
import { Button, IconButton, Notice } from '../../components/ui'
import { backButton } from '../auth/telegram'
import type { Account } from '../auth/Access'
import { issue } from '../cart/model'
import { useBasket } from '../cart/useCart'
import { rubles } from '../catalog/model'
import { modes, type Mode, type Restaurant } from '../restaurant/Restaurant'
import { states } from '../orders/model'
import { DeliveryMap } from './DeliveryMap'
import {
  barrier, blank, consistent, explain, orderAttempt, validate,
  type Draft, type Preview, type Receipt,
} from './model'

interface Props {
  user: Account
  place?: Restaurant
  mode: Mode
  choose: (value: Mode) => void
  active: boolean
  lock: (value: boolean) => void
  back: () => void
  done: (receipt: Receipt) => void
}

export function Checkout({ user, place, mode, choose, active, lock, back, done }: Props) {
  const cache = useQueryClient()
  const cart = useBasket()
  const { data, refresh } = cart
  const [draft, set] = useState(() => blank(user.phone ?? ''))
  const [map, show] = useState(false)
  const close = useCallback(() => show(false), [])
  const [message, notify] = useState('')
  const [busy, wait] = useState(false)
  const [unknown, uncertain] = useState(false)
  const attempt = useRef<ReturnType<typeof orderAttempt> | null>(null)
  const sending = useRef(false)
  const options = place ? modes(place.settings) : []
  const enabled = active && !!data && !cart.pending && !cart.status && !busy && !unknown && options.includes(mode)
  const lastQuote = useRef<Preview | undefined>(undefined)
  const preview = useQuery({
    queryKey: ['preview', user.id, mode, data?.version, data?.subtotal, data?.issues,
      place?.settings.delivery_fee, place?.settings.minimum_delivery_order_amount],
    enabled, staleTime: 0, gcTime: 0, retry: false,
    queryFn: async ({ signal }) => {
      const result = await user.client.authorized<Preview>('post', '/orders/preview', { fulfillment_type: mode }, signal)
      if (!signal.aborted && data && !consistent(data, result, mode)) {
        await refresh({ cancelRefetch: false })
      }
      return result
    },
  })
  const quote = preview.data
  useEffect(() => {
    if (!active) {
      lastQuote.current = undefined
      return
    }
    if (!quote || preview.isFetching || preview.error) return
    const old = lastQuote.current
    if (old && old.fulfillment_type === quote.fulfillment_type &&
        (old.cart_version !== quote.cart_version || old.total !== quote.total ||
         old.delivery_fee !== quote.delivery_fee || old.can_checkout !== quote.can_checkout)) {
      notify('Условия заказа изменились. Проверьте состав и сумму.')
    }
    lastQuote.current = quote
  }, [active, quote, preview.isFetching, preview.error])
  const matches = !!data && !!quote && consistent(data, quote, mode)
  const errors = validate(draft, mode)
  const invalid = Object.keys(errors)[0] as keyof Draft | undefined
  const reason = cart.status || barrier(data, place, mode, matches ? quote?.minimum_delivery_order_amount : undefined) ||
    (quote && !quote.can_checkout ? quote.issues.map(issue).join(' ') : '')
  const ready = enabled && matches && quote?.can_checkout && !reason && !invalid &&
    !preview.isFetching && !preview.error && !cart.fetching
  useEffect(() => {
    if (!active) {
      show(false)
      notify('')
    }
    if (active && !map && !busy && !unknown) return backButton(back)
  }, [active, back, map, busy, unknown])

  async function reload() {
    await Promise.all([refresh(), cache.invalidateQueries({ queryKey: ['restaurant'] })])
    await cache.invalidateQueries({ queryKey: ['preview', user.id] })
  }

  async function submit() {
    if (sending.current) return
    if (!attempt.current) {
      if (!ready || !quote) return
      if (!globalThis.crypto?.randomUUID) {
        notify('Для оформления откройте приложение по защищённому соединению.')
        return
      }
      attempt.current = orderAttempt(user.client, draft, quote, refresh)
    }
    sending.current = true
    wait(true)
    lock(true)
    notify('')
    try {
      const result = await attempt.current()
      if (!result) return
      attempt.current = null
      uncertain(false)
      set(blank(draft.phone))
      cart.notify('')
      done(result)
      lock(false)
    } catch (error) {
      if (error instanceof RequestError && ([409, 422].includes(error.status) ||
        (!unknown && [401, 403].includes(error.status)))) {
        attempt.current = null
        uncertain(false)
        notify(explain(error) + (error.status === 409 ? ' Проверьте заказ ещё раз.' : ''))
        if (error.status === 409) await reload()
        else if (error.status !== 422) await refresh()
        else requestAnimationFrame(() => document.getElementById('order-phone')?.focus())
        lock(false)
      } else {
        uncertain(true)
        notify(explain(error))
        if (error instanceof RequestError && error.status === 401) await refresh()
      }
    } finally {
      sending.current = false
      wait(false)
    }
  }

  if (!active) return null
  function field(key: Exclude<keyof Draft, 'point'>, label: string, placeholder: string, multiline = false) {
    const props = {
      id: 'order-' + key, value: draft[key], placeholder, 'aria-invalid': !!errors[key],
      onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
        set({ ...draft, [key]: event.target.value })
        notify('')
      },
    }
    return <label>{label}
      {multiline ? <textarea {...props} rows={2} /> :
        <input {...props} type={key === 'phone' ? 'tel' : 'text'} autoComplete={key === 'phone' ? 'tel' : 'off'} />}
      {errors[key] && draft[key] && <small className="warning">{errors[key]}</small>}
    </label>
  }

  return <div className="store checkout">
    <main className="pad">
      <header><IconButton label="Назад в корзину" disabled={busy || unknown} onClick={back}><ArrowLeft /></IconButton>
        <h2>Оформление заказа</h2></header>
      <fieldset disabled={busy || unknown}>
        <div className="order-card">
          <h3>Способ получения</h3>
          <div className="switcher">{options.map(option => <button key={option} aria-pressed={option === mode}
            onClick={() => { choose(option); notify('') }}>{option === 'DELIVERY' ? 'Доставка' : 'В заведении'}</button>)}</div>
          {field('phone', 'Телефон', '+1 202 555 0123')}
          {mode === 'DELIVERY' ? <>
            {field('address', 'Адрес доставки', 'Улица, дом, квартира')}
            <button className="map-link" id="order-point" onClick={() => show(true)}>
              <MapPin size={20} />{draft.point ? 'Изменить точку на карте' : 'Указать точку на карте'}
            </button>
            <small>{draft.point && draft.point.lat + ', ' + draft.point.lng + ' · '}Адрес и точка не сверяются автоматически.</small>
            {field('courier', 'Комментарий курьеру', 'Подъезд, этаж, домофон · по желанию')}
          </> : field('table', 'Номер стола', 'По желанию')}
          {field('comment', 'Пожелания к заказу', 'По желанию', true)}
        </div>
      </fieldset>
      <div className="order-card">
        <div className="split"><h3>Ваш заказ</h3><button disabled={busy || unknown} onClick={back}>Изменить</button></div>
        {data?.items.map(row => <div key={row.id} className="order-line">
          <div className="split"><span>{row.quantity} × {row.product_name}</span><span>{rubles(row.item_total)}</span></div>
          {!!row.selected_modifiers.length && <small>{row.selected_modifiers.map(m => m.name).join(', ')}</small>}
          {!row.is_available && <p className="warning">{row.issues.map(issue).join(' ')}</p>}
        </div>)}
        {quote && matches && !preview.error && <div className="order-total">
          <div className="split">Блюда<span>{rubles(quote.subtotal)}</span></div>
          {mode === 'DELIVERY' && <div className="split">Доставка<span>{rubles(quote.delivery_fee)}</span></div>}
          <strong className="split">Итого<span>{rubles(quote.total)}</span></strong>
        </div>}
      </div>
    </main>
    <footer className="dock">
      {message && <p role="alert">{message}</p>}
      {unknown ? <p>Результат неизвестен. Не закрывайте приложение. Повтор отправит тот же заказ с тем же ключом.</p>
        : !busy && <>
          {reason && <p>{reason}</p>}
          {preview.error || cart.status || !place || (quote && !matches && !preview.isFetching) ||
          (quote && !quote.can_checkout && options.includes(mode))
            ? <button onClick={reload}>{preview.error ? explain(preview.error) : 'Проверьте данные.'} Обновить</button>
            : invalid && <button onClick={() => {
              const target = document.getElementById('order-' + invalid)
              target?.focus()
              target?.scrollIntoView({ block: 'center' })
            }}>{errors[invalid]}</button>}
        </>}
      <Button disabled={busy || (!unknown && !ready)} onClick={submit}>
        {busy ? 'Отправляем…' : unknown ? 'Повторить ту же попытку'
          : preview.isFetching ? 'Уточняем сумму…' : 'Оформить заказ' + (quote && matches && !preview.error ? ' · ' + rubles(quote.total) : '')}
      </Button>
    </footer>
    {map && <DeliveryMap place={place} initial={draft.point} close={close} save={point => {
      set({ ...draft, point })
      close()
    }} />}
  </div>
}

export function Success({ receipt, home, track }: { receipt: Receipt; home: () => void; track: () => void }) {
  useEffect(() => backButton(home), [home])
  return <main className="pad success">
    <Notice>
      <strong>Заказ оформлен</strong><br />
      Заказ № {receipt.order_number} · {states[receipt.status] ?? receipt.status}<br />
      {receipt.status === 'NEW' && 'Заказ отправлен. Ожидайте подтверждения ресторана.'}
    </Notice>
    <h2>Итого {rubles(receipt.total)}</h2>
    <Button onClick={track}>Отследить заказ</Button>
    <button onClick={home}>Вернуться в меню</button>
  </main>
}
