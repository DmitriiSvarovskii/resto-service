import { locale, tr } from '@/i18n'
import { days } from './model'

type Fields = Record<string, string>

export function Hours({ values, update, errors, disabled, zone }: {
  values: Fields; update: (patch: Fields) => void; errors: Fields; disabled: boolean; zone: string
}) {
  const weekday = new Intl.DateTimeFormat(locale(), { weekday: 'long', timeZone: 'UTC' })
  function all(value: string) {
    update(Object.fromEntries(days.map(key => [key, value])))
  }
  return <fieldset disabled={disabled} className="week-editor">
    <div className="line"><strong>{zone}</strong>
      <button type="button" className="link" onClick={() => all('')}>{tr('hours.clear')}</button>
    </div>
    {days.map((key, index) => {
      const label = weekday.format(Date.UTC(2024, 0, 1 + index))
      const value = values[key]
      const timed = value.includes('-')
      const [start, end] = value.split('-')
      const set = (next: string) => update({ [key]: next })
      return <div key={key}>
        <div className="week-row">
          <label>{label}
            <select className="field" value={timed ? '-' : value} onChange={e => set(e.target.value)}>
              <option value="" disabled>{tr('hours.unset')}</option>
              <option value="-">{tr('hours.timed')}</option>
              <option value="closed">{tr('hours.off')}</option>
              <option value="24h">{tr('hours.full')}</option>
            </select>
          </label>
          {timed && <>
            <label>{tr('hours.start')}<input type="time" className="field" value={start}
              aria-label={label + ' · ' + tr('hours.start')} onChange={e => set(e.target.value + '-' + end)} /></label>
            <label>{tr('hours.end')}<input type="time" className="field" value={end}
              aria-label={label + ' · ' + tr('hours.end')} onChange={e => set(start + '-' + e.target.value)} /></label>
          </>}
          {value && <button type="button" className="link" onClick={() => all(value)}>{tr('hours.apply')}</button>}
        </div>
        {errors[key] && <small role="alert">{tr('hours.invalid')}</small>}
      </div>
    })}
  </fieldset>
}
