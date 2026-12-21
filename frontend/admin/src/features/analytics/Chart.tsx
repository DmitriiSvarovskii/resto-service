import { tr, num } from '@/i18n'
import { useEffect, useRef, useState } from 'react'
import { rupees } from '@/utils'
import { local, type Period } from './model'

type Hint = { index: number; source: 'mouse' | 'touch' | 'keyboard' }

export function Chart({ data, money = false }: { data: Period; money?: boolean }) {
  const [hint, show] = useState<Hint>()
  const plot = useRef<HTMLDivElement>(null)
  const [width, resize] = useState(320)
  const rows = data.series
  const peak = Math.max(0, ...rows.map(row => row.created_count))
  const hourly = data.period.granularity === 'hour'
  const title = money ? tr('analytics.completedOrderTotal') : tr('analytics.ordersPlaced')
  const label = (index: number, full = false) => local(rows[index].start_at, data.timezone,
    hourly ? { hour: '2-digit', minute: '2-digit', ...(full && { day: '2-digit', month: '2-digit', timeZoneName: 'shortOffset' }) }
      : { day: '2-digit', month: '2-digit', ...(full && { year: 'numeric' }) })
  const step = 100 / Math.max(rows.length, 1)
  const center = (i: number) => (i + .5) * step
  const bar = Math.min(step * .72, 3600 / width)
  const slots = Math.min(rows.length, Math.max(2, Math.floor(width / 56)))
  const labels = Array.from({ length: slots }, (_, i) =>
    Math.round(i * (rows.length - 1) / Math.max(1, slots - 1)))
  const ticks = money ? data.amount_ticks.map(tick => ({ y: tick.height_bp / 100, text: rupees(tick.amount) }))
    : Array.from(new Set([0, ...[1, 2, 3, 4].map(n => Math.round(peak * n / 4))]),
      n => ({ y: 100 * n / (peak || 1), text: num(n) }))
  const empty = money ? !rows.some(item => item.completed_amount !== '0') : !peak
  const index = hint?.index ?? -1
  const row = rows[index]

  useEffect(() => {
    const node = plot.current
    if (!node) return
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) resize(entry.contentRect.width)
    })
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (hint?.source !== 'touch') return
    function dismiss(event: PointerEvent) {
      if (!plot.current?.contains(event.target as Node)) show(undefined)
    }
    document.addEventListener('pointerdown', dismiss, true)
    return () => document.removeEventListener('pointerdown', dismiss, true)
  }, [hint?.source])

  return <section className="panel metric-chart">
    <h2>{title}</h2>
    <div className="plot">
      <div className="tick-labels" aria-hidden="true">{ticks.map(tick =>
        <span key={tick.y} style={{ bottom: tick.y + '%' }}>{tick.text}</span>)}</div>
      <div className="plot-body" ref={plot}>
        <svg className="chart-svg" role="group" tabIndex={rows.length ? 0 : undefined}
          aria-label={tr('chart.arrows', { title })}
          onMouseDown={event => event.preventDefault()}
          onFocus={event => {
            if (event.currentTarget.matches(':focus-visible')) show({ index: 0, source: 'keyboard' })
          }}
          onBlur={() => show(undefined)}
          onPointerLeave={event => { if (event.pointerType === 'mouse') show(undefined) }}
          onPointerUp={event => {
            if (event.pointerType === 'mouse' || !rows.length) return
            const box = event.currentTarget.getBoundingClientRect()
            const i = Math.floor((event.clientX - box.left) * rows.length / box.width)
            if (i >= 0 && i < rows.length) show({ index: i, source: 'touch' })
          }}
          onKeyDown={event => {
            if (event.key === 'Escape') { show(undefined); return }
            const keys: Record<string, number> = { ArrowLeft: index - 1, ArrowRight: index + 1,
              ArrowDown: index - 1, ArrowUp: index + 1, Home: 0, End: rows.length - 1 }
            const next = keys[event.key]
            if (typeof next === 'number') {
              event.preventDefault()
              show({ index: Math.max(0, Math.min(next, rows.length - 1)), source: 'keyboard' })
            }
          }}>
          {ticks.map(tick => <line key={tick.y} x1="0" x2="100%" y1={100 - tick.y + '%'} y2={100 - tick.y + '%'}
            stroke="var(--border)" strokeWidth={1} />)}
          {rows.map((item, i) => {
            const height = money ? item.amount_height_bp / 100 : 100 * item.created_count / (peak || 1)
            if (!height) return null
            return <svg className="chart-bar" key={item.start_at} x={center(i) - bar / 2 + '%'}
              style={{ width: bar + '%', height: height + '%' }} y={100 - height + '%'} overflow="hidden">
              <rect width="100%" height="200%" rx="3" ry="3" fill={money ? '#16734c' : 'var(--primary)'}
                onPointerEnter={event => {
                  if (event.pointerType === 'mouse') show({ index: i, source: 'mouse' })
                }}
                onPointerLeave={event => { if (event.pointerType === 'mouse') show(undefined) }} />
            </svg>
          })}
        </svg>
        <div className="chart-axis" aria-hidden="true">{labels.map(i =>
          <span key={i} style={{ left: 'clamp(18px, ' + center(i) + '%, 100% - 18px)' }}>{label(i)}</span>)}</div>
        {empty && <p className="chart-empty">{!rows.length ? tr('analytics.thePeriodHasJustStarted')
          : money ? tr('analytics.theTotalForThisPeriodIs') : tr('analytics.noOrdersInThisPeriod')}</p>}
        <div aria-live="polite" aria-atomic="true">
          {row && <div role="tooltip" className="chart-tip" style={{
            left: center(index) + '%', transform: 'translateX(-' + center(index) + '%)',
          }}>
            <span>{label(index, true)}</span>
            {money ? <><b>{tr('analytics.total')} {rupees(row.completed_amount)}</b>
              <span>{tr('navigation.dishes')} {rupees(row.items_amount)}</span>
              <span>{tr('method.DELIVERY')} {rupees(row.delivery_amount)}</span></>
              : <b>{tr('analytics.orders')} {num(row.created_count)}</b>}
          </div>}
        </div>
      </div>
    </div>
    <div className="sr-only"><table>
      <caption>{title} {tr('analytics.intervalData')}</caption>
      <thead><tr>
        <th scope="col">{tr('analytics.interval')}</th>
        {money ? <><th scope="col">{tr('analytics.total')}</th><th scope="col">{tr('navigation.dishes')}</th><th scope="col">{tr('method.DELIVERY')}</th></>
          : <th scope="col">{tr('navigation.orders')}</th>}
      </tr></thead>
      <tbody>{rows.map((item, i) => <tr key={item.start_at}>
        <th scope="row">{label(i, true)}</th>
        {money ? <><td>{rupees(item.completed_amount)}</td><td>{rupees(item.items_amount)}</td>
          <td>{rupees(item.delivery_amount)}</td></> : <td>{num(item.created_count)}</td>}
      </tr>)}</tbody>
    </table></div>
  </section>
}
