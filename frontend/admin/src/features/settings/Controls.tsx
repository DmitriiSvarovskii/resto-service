import { useEffect, useState } from 'react'
import { Switch } from '@/components/ui'
import { useRestaurant, useUpdateRestaurant } from '@/hooks/useRestaurant'
import { exclusive } from '@/utils'
import { flagPatch, type Flag, type Restaurant } from './model'
import './settings.css'

export type Notice = { text: string; error?: boolean }
export function Message({ notice }: { notice?: Notice }) {
  return notice && <div role={notice.error ? 'alert' : 'status'}
    className={'notice ' + (notice.error ? 'danger' : 'success')}>{notice.text}</div>
}

const switches = {
  accepting_orders: 'Принимать заказы', delivery_enabled: 'Заказы на доставку', dine_in_enabled: 'Заказы в заведении',
}

export function Controls({ restaurant, quick = false }: { restaurant: Restaurant; quick?: boolean }) {
  const { pending, save } = useUpdateRestaurant()
  const [guard] = useState(exclusive)
  const [notice, notify] = useState<Notice>()
  const settings = restaurant.settings
  const label = settings.accepting_orders ? 'Принимаем заказы' : 'Приём заказов приостановлен'
  function toggle(key: Flag) {
    return guard(async () => {
      if (pending) return
      if (key === 'accepting_orders' && settings[key] && !window.confirm(
        'Приостановить приём заказов? Клиенты не смогут оформлять новые заказы. Уже оформленные заказы останутся доступны для обработки.',
      )) return
      notify(undefined)
      try {
        await save({ block: 'flags', body: flagPatch(key, !settings[key]), before: { ...settings } })
        notify({ text: 'Настройка сохранена' })
      } catch (error) {
        notify({ error: true, text: error instanceof ApiError ? error.message : 'Не удалось сохранить настройку.' })
      }
    })
  }
  useEffect(() => {
    if (!notice || notice.error) return
    const timeout = window.setTimeout(() => notify(undefined), 3000)
    return () => window.clearTimeout(timeout)
  }, [notice])
  function control(key: Flag) {
    return <Switch checked={settings[key]} disabled={pending} aria-label={switches[key]}
      onCheckedChange={() => toggle(key)} />
  }
  if (quick) return <div className="quick-orders">
    <div><p title={restaurant.name}>{restaurant.name}</p><b>{label}</b></div>
    {control('accepting_orders')}
    {notice && <button className="quick-message" onClick={() => notify(undefined)}><Message notice={notice} /></button>}
  </div>
  return <section className="panel">
    <header className="panel-head"><h2>Приём заказов</h2></header>
    <div className="settings-body">
      {(Object.keys(switches) as Flag[]).map(key =>
        <div key={key} className="line order-control">
          {switches[key]}{control(key)}
        </div>)}
      <p>Переключатели сохраняются сразу. Пауза не меняет выбранные способы получения.</p>
      {settings.accepting_orders && !settings.delivery_enabled && !settings.dine_in_enabled &&
        <div className="notice warning">Оба способа получения отключены. Клиенты не смогут оформить заказ.</div>}
      <Message notice={notice} />
    </div>
  </section>
}

export function HeaderOrders() {
  const { data, error, refetch } = useRestaurant()
  if (error) return <button className="link ml-auto" onClick={() => refetch()}>Обновить статус приёма</button>
  return data ? <Controls restaurant={data} quick /> : null
}
