import { useCallback, useState } from 'react'
import { ChevronRight, MapPin, Phone } from 'lucide-react'
import { BottomSheet } from '../../components/ui'
import { rubles } from '../catalog/model'

export interface Restaurant {
  name: string
  address: string | null
  phone: string | null
  description: string | null
  latitude: string | null
  longitude: string | null
  is_active: boolean
  settings: {
    accepting_orders: boolean
    delivery_enabled: boolean
    dine_in_enabled: boolean
    delivery_fee: string
    minimum_delivery_order_amount: string
  }
}

const labels = { DELIVERY: 'Доставка', DINE_IN: 'В заведении' }
export type Mode = keyof typeof labels
export function modes(settings: Pick<Restaurant['settings'], 'delivery_enabled' | 'dine_in_enabled'>) {
  const result: Mode[] = []
  if (settings.delivery_enabled) result.push('DELIVERY')
  if (settings.dine_in_enabled) result.push('DINE_IN')
  return result
}

export function RestaurantHeader({ data, choice, choose, orders }: { orders: () => void; data: Restaurant; choice?: Mode; choose: (mode: Mode) => void }) {
  const [open, show] = useState(false)
  const close = useCallback(() => show(false), [])
  const { name, settings, address, description, phone, latitude, longitude } = data
  const options = modes(settings)
  const mode = choice ?? options[0]
  const valid = options.includes(mode)
  const active = data.is_active && settings.accepting_orders && options.length > 0
  const point = latitude != null && longitude != null
  return <header className="restaurant pad">
    <div className="menu-heading"><h1>{name}</h1><button onClick={orders}>Заказы</button></div>
    <div className="status-row flex items-center justify-between gap-2">
      <span className={active ? 'open' : ''}>{active ? 'Принимаем заказы' : 'Приём заказов приостановлен'}</span>
      {(address || description || phone || point) && <button className="about" onClick={() => show(true)}>
        О месте <ChevronRight size={16} />
      </button>}
    </div>
    {options.length > 1 || (!valid && options.length > 0)
      ? <div className="switcher" role="group" aria-label="Способ получения">
          {options.map(option => <button key={option} aria-pressed={mode === option}
            onClick={() => choose(option)}>{labels[option]}</button>)}
        </div>
      : options.length === 1 && <strong className="single">{labels[mode]}</strong>}
    {!valid && options.length > 0 && <p className="terms">Прежний способ недоступен. Выберите другой.</p>}
    {valid && mode === 'DELIVERY' && <p className="terms">
      Доставка {rubles(settings.delivery_fee)}
      {BigInt(settings.minimum_delivery_order_amount) > 0n && ' · Заказ от ' + rubles(settings.minimum_delivery_order_amount)}
    </p>}
    {valid && mode === 'DINE_IN' && address && <p className="terms">{address}</p>}
    {open && <BottomSheet title="О месте" close={close}>
      <div className="place">
        <h3>{name}</h3>
        {description && <p>{description}</p>}
        {address && <p>{address}</p>}
        {phone && <a href={'tel:' + phone}><Phone size={18} />{phone}</a>}
        {point && <a href={'https://www.openstreetmap.org/?mlat=' + latitude + '&mlon=' + longitude}
          target="_blank" rel="noreferrer"><MapPin size={18} />На карте</a>}
      </div>
    </BottomSheet>}
  </header>
}
