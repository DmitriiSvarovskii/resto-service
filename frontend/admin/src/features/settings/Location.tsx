import { useEffect, useRef, useState } from 'react'
import { locationFields } from './model'
import type { createMap } from './map'

interface Props {
  latitude: string
  longitude: string
  disabled: boolean
  error?: string
  update: (values: ReturnType<typeof locationFields>) => void
}

export function Location({ latitude, longitude, disabled, update, error }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const map = useRef<ReturnType<typeof createMap> | null>(null)
  const selection = useRef({ latitude, longitude, disabled, update })
  const [attempt, retry] = useState(0)
  const [status, report] = useState<'loading' | 'ready' | 'tiles' | 'failed'>('loading')

  useEffect(() => {
    selection.current = { latitude, longitude, disabled, update }
    map.current?.sync(latitude, longitude, disabled)
  }, [latitude, longitude, disabled, update])

  useEffect(() => {
    let cancelled = false
    report('loading')
    import('./map').then(({ createMap }) => {
      if (cancelled || !host.current) return
      const current = selection.current
      map.current = createMap(host.current, point => selection.current.update(locationFields(point)),
        available => { if (!cancelled) report(available ? 'ready' : 'tiles') })
      map.current.sync(current.latitude, current.longitude, current.disabled)
      report('ready')
    }).catch(() => {
      if (!cancelled) {
        map.current?.remove()
        map.current = null
        report('failed')
      }
    })
    return () => {
      cancelled = true
      map.current?.remove()
      map.current = null
    }
  }, [attempt])

  return <section className="restaurant-location">
    <h3>Местоположение ресторана</h3>
    <p>Укажите местоположение ресторана на карте</p>
    <div key={attempt} className="restaurant-map" ref={host} aria-label="Карта для выбора местоположения" />
    {status === 'loading' && <p role="status">Загрузка карты…</p>}
    {(status === 'failed' || status === 'tiles') && <div className="notice warning" role="status">
      Карта временно недоступна. Остальные поля можно сохранить.{' '}
      <button type="button" className="link" onClick={() => {
        if (map.current) map.current.retry()
        else retry(attempt + 1)
      }}>Повторить</button>
    </div>}
    <div className="line">
      <p aria-live="polite">{latitude && longitude ? 'Координаты: ' + latitude + ', ' + longitude : 'Местоположение не выбрано'}</p>
      <button className="link" type="button" disabled={disabled || !latitude}
        onClick={() => update(locationFields(null))}>Очистить местоположение</button>
    </div>
    {error && <small role="alert">{error}</small>}
  </section>
}
