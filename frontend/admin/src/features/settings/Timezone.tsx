import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Input } from '@/components/ui'
import { get } from '@/features/auth/session'

const names: Record<string, string> = {
  'Europe/Moscow': 'Москва', 'Asia/Yekaterinburg': 'Екатеринбург', 'Asia/Novosibirsk': 'Новосибирск',
  'Asia/Tomsk': 'Томск', 'Asia/Vladivostok': 'Владивосток', 'Europe/Kaliningrad': 'Калининград',
  'Asia/Kolkata': 'Дели', 'Asia/Dubai': 'Дубай', 'Asia/Irkutsk': 'Иркутск', 'Asia/Omsk': 'Омск',
  'Europe/Samara': 'Самара', 'Asia/Krasnoyarsk': 'Красноярск', 'Asia/Kamchatka': 'Камчатка',
}
const title = (id: string) => names[id] ? names[id] + ' — ' + id : id

export function Timezone({ value, change, disabled }: {
  value: string; change: (zone: string) => void; disabled: boolean
}) {
  const [search, find] = useState('')
  const { data, error, refetch } = useQuery({
    queryKey: ['timezones'], staleTime: Infinity,
    queryFn: ({ signal }) => get<string[]>('/timezones', signal),
  })
  const options = data?.filter(id => id !== value && title(id).toLowerCase().includes(search.trim().toLowerCase()))
  return <section className="settings-body zone-picker">
    <h3>Часовой пояс</h3>
    <div className="settings-fields">
      <Input type="search" aria-label="Поиск часового пояса" placeholder="Город или IANA-зона"
        value={search} disabled={disabled || !data} onChange={event => find(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter') event.preventDefault() }} />
      <select className="field" aria-label="Часовой пояс" value={value} disabled={disabled || !data}
        onChange={event => { change(event.target.value); find('') }}>
        <option value={value}>{title(value)}</option>
        {options?.map(id => <option key={id} value={id}>{title(id)}</option>)}
      </select>
    </div>
    {error && <button type="button" className="link" onClick={() => refetch()}>Ошибка загрузки зон. Повторить</button>}
    {search && !options?.length && <p>Других совпадений нет</p>}
    <p>Смена зоны меняет календарные границы аналитики. Время заказов и сроки отмены сохраняются.</p>
  </section>
}
