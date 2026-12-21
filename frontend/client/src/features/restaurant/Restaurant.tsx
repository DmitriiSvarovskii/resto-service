import { locale, num, tr } from '../../i18n'
import { LanguageSwitch } from '../../i18n/Language'
import { useCallback, useState } from 'react'
import { ChevronRight, MapPin, Phone } from 'lucide-react'
import { BottomSheet, Notice } from '../../components/ui'
import { rupees } from '../catalog/model'

export interface DeliveryArea { id: string; name: string; fee: string }

export interface Restaurant {
  delivery_areas: DeliveryArea[]
  name: string
  address: string | null
  phone: string | null
  description: string | null
  latitude: string | null
  longitude: string | null
  timezone: string
  hours_status: { weekday: number; current: string | null; opens_today: string | null } | null
  is_active: boolean
  settings: {
    working_hours: string[] | null
    average_delivery_time_minutes: number | null
    accepting_orders: boolean
    delivery_enabled: boolean
    dine_in_enabled: boolean
    delivery_pricing_mode: 'FIXED' | 'AREA'
    delivery_fee: string
    minimum_delivery_order_amount: string
  }
}

const labels = { get DELIVERY() { return tr('common.delivery') }, get DINE_IN() { return tr('common.dine') } }
export type Mode = keyof typeof labels
export function modes(settings: Pick<Restaurant['settings'], 'delivery_enabled' | 'dine_in_enabled'>) {
  const result: Mode[] = []
  if (settings.delivery_enabled) result.push('DELIVERY')
  if (settings.dine_in_enabled) result.push('DINE_IN')
  return result
}

export function RestaurantHeader({ data, choice, choose, orders }: { orders: () => void; data?: Restaurant; choice?: Mode; choose: (mode: Mode) => void }) {
  const [open, show] = useState(false)
  const close = useCallback(() => show(false), [])
  return <header className="restaurant pad">
    <div className="menu-heading"><h1>{data?.name}</h1><LanguageSwitch /><button onClick={orders}>{tr('common.orders')}</button></div>
    {data && <Details data={data} choice={choice} choose={choose} about={() => show(true)} />}
    {open && <BottomSheet title={tr('menu.about')} close={close}>
      {data ? <Place data={data} /> : <Notice>{tr('menu.restaurant')}</Notice>}
    </BottomSheet>}
  </header>
}

function Details({ data, choice, choose, about }: {
  data: Restaurant; choice?: Mode; choose: (mode: Mode) => void; about: () => void
}) {
  const { settings, address, description, phone, latitude, longitude } = data
  const options = modes(settings)
  const mode = choice ?? options[0]
  const valid = options.includes(mode)
  const active = data.is_active && settings.accepting_orders && options.length > 0
  const [week, showWeek] = useState(false)
  const closeWeek = useCallback(() => showWeek(false), [])
  const status = data.hours_status
  const schedule = settings.working_hours
  const weekday = new Intl.DateTimeFormat(locale(), { weekday: 'long', timeZone: 'UTC' })
  const minutes = settings.average_delivery_time_minutes
  const fee = rupees(settings.delivery_fee)
  const point = latitude != null && longitude != null
  return <>
    <div className="status-row flex items-center justify-between gap-2">
      {schedule && status ? <button className="hours-trigger" onClick={() => showWeek(true)} aria-haspopup="dialog">
        <span className={status.current ? 'open' : 'closed'}>
          {status.current === '24h' ? tr('hours.fullOpen') : status.current
            ? tr('hours.open', { interval: status.current.replace('-', '–') })
            : status.opens_today ? tr('hours.next', { time: status.opens_today })
            : schedule[status.weekday] === 'closed' ? tr('hours.dayOff')
            : tr('hours.closed', { interval: schedule[status.weekday].replace('-', '–') })}
        </span>
      </button> : <span className={active ? 'open' : 'closed'}>{active ? tr('menu.open') : tr('menu.paused')}</span>}
      {(address || description || phone || point) && <button className="about" onClick={about}>
        {tr('menu.about')} <ChevronRight size={16} />
      </button>}
    </div>
    {status && !active && <p className="hint">{tr('menu.paused')}</p>}
    {week && schedule && <BottomSheet title={tr('hours.title')} close={closeWeek}>
      <p className="hint">{data.timezone}</p>
      {schedule.map((day, i) => <div className="week-day" key={i} aria-current={i === status?.weekday ? 'date' : undefined}>
        <span>{weekday.format(Date.UTC(2024, 0, 1 + i))}</span>
        <span>{day === 'closed' ? tr('hours.off') : day === '24h' ? tr('hours.full')
          : day.slice(0, 5) > day.slice(6) ? tr('hours.night', { interval: day.replace('-', '–') })
          : day.replace('-', '–')}</span>
      </div>)}
    </BottomSheet>}
    {options.length > 1 || (!valid && options.length > 0)
      ? <div className="switcher" role="group" aria-label={tr('common.method')}>
          {options.map(option => <button key={option} aria-pressed={mode === option}
            onClick={() => choose(option)}>{labels[option]}</button>)}
        </div>
      : options.length === 1 && <strong className="single">{labels[mode]}</strong>}
    {!valid && options.length > 0 && <p className="terms">{tr('menu.unavailable')}</p>}
    {valid && mode === 'DELIVERY' && <p className="terms">
      {minutes ? tr('hours.delivery', { fee, minutes: num(minutes) }) : tr('menu.delivery', { fee })}
      {BigInt(settings.minimum_delivery_order_amount) > 0n &&
        <small className="minimum-order">{tr('menu.minimum', { amount: rupees(settings.minimum_delivery_order_amount) })}</small>}
    </p>}
    {valid && mode === 'DINE_IN' && address && <p className="terms">{address}</p>}
  </>
}

function Place({ data }: { data: Restaurant }) {
  const { name, address, description, phone, latitude, longitude } = data
  const point = latitude != null && longitude != null
  return <div className="place">
        <h3>{name}</h3>
        {description && <p>{description}</p>}
        {address && <p>{address}</p>}
        {phone && <a href={'tel:' + phone}><Phone size={18} />{phone}</a>}
        {point && <a href={'https://www.openstreetmap.org/?mlat=' + latitude + '&mlon=' + longitude}
          target="_blank" rel="noreferrer"><MapPin size={18} />{tr('menu.map')}</a>}
  </div>
}
