import { tr, renderMessage } from '@/i18n'
import { useEffect, useState } from 'react'
import { ApiError } from '@/api/http'
import { Switch } from '@/components/ui'
import { useRestaurant, useUpdateRestaurant } from '@/hooks/useRestaurant'
import { exclusive } from '@/utils'
import { flagPatch } from './updates'
import type { Flag, Restaurant } from './model'
import './settings.css'

export type Notice = { text: string; error?: boolean }
export function Message({ notice }: { notice?: Notice }) {
  return notice && <div role={notice.error ? 'alert' : 'status'}
    className={'notice ' + (notice.error ? 'danger' : 'success')}>{renderMessage(notice.text)}</div>
}

const switches = {
  accepting_orders: 'settings.acceptOrders', delivery_enabled: 'settings.deliveryOrders', dine_in_enabled: 'settings.dineInOrders',
} as const

export function Controls({ restaurant, quick = false }: { restaurant: Restaurant; quick?: boolean }) {
  const { pending, save } = useUpdateRestaurant()
  const [guard] = useState(exclusive)
  const [notice, notify] = useState<Notice>()
  const settings = restaurant.settings
  const label = settings.accepting_orders ? tr('settings.acceptingOrders') : tr('settings.ordersPaused')
  function toggle(key: Flag) {
    return guard(async () => {
      if (pending) return
      if (key === 'accepting_orders' && settings[key] && !window.confirm(
        tr('settings.pauseNewOrdersCustomersWillBe'),
      )) return
      notify(undefined)
      try {
        await save({ block: 'flags', body: flagPatch(key, !settings[key]), before: { ...settings } })
        notify({ text: 'settings.settingSaved' })
      } catch (error) {
        notify({ error: true, text: error instanceof ApiError ? error.message : 'settings.couldNotSaveThisSetting' })
      }
    })
  }
  useEffect(() => {
    if (!notice || notice.error) return
    const timeout = window.setTimeout(() => notify(undefined), 3000)
    return () => window.clearTimeout(timeout)
  }, [notice])
  function control(key: Flag) {
    return <Switch checked={settings[key]} disabled={pending} aria-label={tr(switches[key])}
      onCheckedChange={() => toggle(key)} />
  }
  if (quick) return <div className="quick-orders">
    <div><p title={restaurant.name}>{restaurant.name}</p><b>{label}</b></div>
    {control('accepting_orders')}
    {notice && <button className="quick-message" onClick={() => notify(undefined)}><Message notice={notice} /></button>}
  </div>
  return <section className="panel">
    <header className="panel-head"><h2>{tr('settings.orderAcceptance')}</h2></header>
    <div className="settings-body">
      {(Object.keys(switches) as Flag[]).filter(key => key !== 'delivery_enabled').map(key =>
        <div key={key} className="line order-control">
          {tr(switches[key])}{control(key)}
        </div>)}
      <p>{tr('settings.changesAreSavedImmediatelyPausingOrders')}</p>
      {settings.accepting_orders && !settings.delivery_enabled && !settings.dine_in_enabled &&
        <div className="notice warning">{tr('settings.bothFulfillmentMethodsAreDisabledCustomers')}</div>}
      <Message notice={notice} />
    </div>
  </section>
}

export function HeaderOrders() {
  const { data, error, refetch } = useRestaurant()
  if (error) return <button className="link ml-auto" onClick={() => refetch()}>{tr('settings.refreshOrderAcceptance')}</button>
  return data ? <Controls restaurant={data} quick /> : null
}
