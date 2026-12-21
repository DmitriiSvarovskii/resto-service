import { tr, type Key } from '@/i18n'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Input } from '@/components/ui'
import { get } from '@/features/auth/session'

const names: Record<string, Key> = {
  'Europe/Moscow': 'settings.moscow', 'Asia/Yekaterinburg': 'settings.yekaterinburg', 'Asia/Novosibirsk': 'settings.novosibirsk',
  'Asia/Tomsk': 'settings.tomsk', 'Asia/Vladivostok': 'settings.vladivostok', 'Europe/Kaliningrad': 'settings.kaliningrad',
  'Asia/Kolkata': 'settings.kolkata', 'Asia/Dubai': 'settings.dubai', 'Asia/Irkutsk': 'settings.irkutsk', 'Asia/Omsk': 'settings.omsk',
  'Europe/Samara': 'settings.samara', 'Asia/Krasnoyarsk': 'settings.krasnoyarsk', 'Asia/Kamchatka': 'settings.kamchatka',
}
const title = (id: string) => names[id] ? tr(names[id]) + ' — ' + id : id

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
    <h3>{tr('settings.timeZone')}</h3>
    <div className="settings-fields">
      <Input type="search" aria-label={tr('settings.searchTimeZones')} placeholder={tr('settings.cityOrIANATimeZone')}
        value={search} disabled={disabled || !data} onChange={event => find(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter') event.preventDefault() }} />
      <select className="field" aria-label={tr('settings.timeZone')} value={value} disabled={disabled || !data}
        onChange={event => { change(event.target.value); find('') }}>
        <option value={value}>{title(value)}</option>
        {options?.map(id => <option key={id} value={id}>{title(id)}</option>)}
      </select>
    </div>
    {error && <button type="button" className="link" onClick={() => refetch()}>{tr('settings.couldNotLoadTimeZonesRetry')}</button>}
    {search && !options?.length && <p>{tr('settings.noOtherMatches')}</p>}
    <p>{tr('settings.changingTheTimeZoneChangesCalendar')}</p>
  </section>
}
