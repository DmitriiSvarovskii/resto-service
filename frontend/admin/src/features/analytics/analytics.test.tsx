import { QueryClient, QueryObserver } from '@tanstack/react-query'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/http'
import { HistoryPanels, Operations } from '@/pages/Overview'
import { listOptions } from '@/features/orders/management'
import { Chart } from './Chart'
import { average, interval, liveOptions, local, midnightDelay, periodKey, presets, validRange,
  type Period, type Range } from './model'

vi.mock('@/features/auth/session', () => ({ get: vi.fn(), patch: vi.fn() }))

const start = '2025-01-01T21:00:00Z'
const end = '2025-01-01T22:00:00Z'
const amounts = { completed_amount: '0', delivery_amount: '0', items_amount: '0' }
const empty: Period = {
  as_of: end, currency: 'RUB', timezone: 'Europe/Moscow', next_local_midnight: '2025-01-02T21:00:00Z',
  period: { date_from: '2025-01-02', date_to: '2025-01-02', granularity: 'hour', end_exclusive: end },
  summary: { ...amounts, created_count: 0, completed_count: 0, average_check: null },
  series: [{ ...amounts, start_at: start, end_exclusive: end, created_count: 0, amount_height_bp: 0 }],
  amount_ticks: [{ amount: '0', height_bp: 0 }], top_products: [],
  status_counts: { NEW: 0, CONFIRMED: 0, PREPARING: 0, READY: 0, OUT_FOR_DELIVERY: 0, COMPLETED: 0, CANCELLED: 0, REJECTED: 0 },
  fulfillment: { DELIVERY: { count: 0, percent: null }, DINE_IN: { count: 0, percent: null } },
}

describe('restaurant overview', () => {
  it('uses separate dates, ranges and zones', () => {
    const keys = (Object.keys(presets) as Range['period'][]).map(period => JSON.stringify(periodKey({ period })))
    expect(new Set(keys).size).toBe(6)
    expect(periodKey({ period: 'today' }, 'UTC')).not.toEqual(periodKey({ period: 'today' }, empty.timezone))
    expect(validRange('2025-01-01', '2025-04-02')).toBe(true)
    expect(validRange('2025-01-01', '2025-04-03')).toBe(false)
    expect(validRange('2025-01-01', '')).toBe(false)
    expect(validRange('2025-01-02', '2025-01-01')).toBe(false)
    expect(local(start, empty.timezone, { day: '2-digit', month: '2-digit' })).toContain('02.01')
  })

  it('renders empty intervals and a zero scale', () => {
    const html = renderToStaticMarkup(<HistoryPanels data={empty} />)
    expect(html).toContain('Заказов за период нет')
    expect(html).toContain('Проданных блюд нет')
    expect(html).not.toMatch(/NaN|Infinity/)
    expect(html).not.toMatch(/role="slider"|role="tooltip"|<details|<rect/)
    expect(html).toContain('class="sr-only"')
    expect(html).toContain('<table>')
    expect(html).toContain('Доставка')
    for (const label of ['Интервал', 'Заказы', 'Всего', 'Блюда', 'Доставка']) {
      expect(html).toContain('<th scope="col">' + label + '</th>')
    }
    expect(html).toContain('Данные по интервалам')
  })

  it('starts neutral, keeps integer ticks and skips zero bars without dropping intervals', () => {
    const data = { ...empty, series: Array.from({ length: 24 }, (_, i) => ({
      ...empty.series[0], start_at: new Date(Date.parse(start) + i * 3600000).toISOString(),
      created_count: i === 0 ? 0 : 3,
    })) }
    const html = renderToStaticMarkup(<Chart data={data} />)
    expect(html.match(/<rect /g)).toHaveLength(23)
    expect(html.match(/scope="row"/g)).toHaveLength(24)
    expect(html).toContain('rx="3"')
    expect(html).toContain('fill="var(--primary)"')
    expect(html).not.toMatch(/role="tooltip"|aria-valuenow|chart-caption|var\(--light\)/)
    const ticks = html.split('class="tick-labels"')[1].split('</div>')[0]
    expect(ticks.match(/>[0-9]+<\/span>/g)).toEqual(['>0</span>', '>1</span>', '>2</span>', '>3</span>'])
    const axis = html.split('class="chart-axis"')[1].split('</div>')[0]
    expect(axis.match(/<span/g)?.length).toBeLessThan(24)
  })

  it('keeps exact kopecks, large amounts and server heights', () => {
    expect([null, '500.50', '333.33', '300.00'].map(average)).toEqual(['—', '500,50 ₽', '333,33 ₽', '300 ₽'])
    const amount = '9007199254740993'
    const point = { ...empty.series[0], completed_amount: amount, amount_height_bp: 4321 }
    const html = renderToStaticMarkup(<Chart money data={{ ...empty, series: [point, { ...point, start_at: end }] }} />)
    expect(html.replace(/\s/g, '')).toContain(amount + '₽')
    expect(html).toContain('height:43.21%')
    const data = { ...empty, summary: { ...empty.summary, created_count: 3 },
      fulfillment: { DELIVERY: { count: 1, percent: '33.3' }, DINE_IN: { count: 2, percent: '66.7' } } }
    expect(renderToStaticMarkup(<HistoryPanels data={data} />)).toContain('33,3%')
  })

  it('links to stopped products and separates the active filter from a status', () => {
    const stopped = { count: 0, items: [] }
    const html = renderToStaticMarkup(<MemoryRouter><Operations data={{ ...empty,
      stop_list: { products: stopped, modifiers: stopped }, recent_orders: [], active_count: 0 }} /></MemoryRouter>)
    expect(html).toContain('/products?is_active=true&amp;is_available=false')
    expect(html).toContain('/modifiers')
    expect(listOptions(2, false, 'active', 'DELIVERY', '').queryKey[1]).toMatchObject({
      active_only: true, status: undefined, fulfillment_type: 'DELIVERY', page: 2,
    })
    expect(listOptions(1, false, '', '', '').queryKey[1].active_only).toBeUndefined()
  })

  it('schedules polling, focus and relative rollover', () => {
    expect(liveOptions).toMatchObject({ refetchInterval: 15000, refetchIntervalInBackground: false,
      refetchOnWindowFocus: 'always' })
    expect(interval(empty)).toBe(300000)
    expect(interval({ ...empty, as_of: empty.next_local_midnight })).toBe(false)
    vi.useFakeTimers()
    try {
      vi.setSystemTime(new Date(start))
      expect(midnightDelay(end)).toBe(3600500)
      vi.advanceTimersByTime(3601000)
      expect(midnightDelay(end)).toBe(1000)
    } finally { vi.useRealTimers() }
  })

  it('cancels the obsolete request, refetches only the selected range and clears on logout', async () => {
    const client = new QueryClient()
    const old = periodKey({ period: 'today' })
    const key = periodKey({ period: 'yesterday' })
    let aborted = false
    const observer = new QueryObserver(client, { queryKey: old, queryFn: ({ signal }) =>
      new Promise<string>(resolve => signal.addEventListener('abort', () => { aborted = true; resolve('late') })) })
    const close = observer.subscribe(() => {})
    observer.setOptions({ queryKey: key, queryFn: async () => 'new' })
    expect(aborted).toBe(true)
    expect(observer.getCurrentResult().data).toBeUndefined()
    expect((await observer.refetch()).data).toBe('new')
    expect(client.getQueryData(old)).toBeUndefined()
    close()
    client.clear()
    expect(client.getQueryData(key)).toBeUndefined()
  })

  it.each([401, 403, 422, 503, 0])('keeps live results on period failure %s', async status => {
    const client = new QueryClient()
    client.setQueryData(liveOptions.queryKey, { active_count: 5 })
    const error = new ApiError(status, status === 422 ? 'VALIDATION_ERROR' : 'NETWORK')
    await expect(client.fetchQuery({ queryKey: periodKey({ period: 'today' }), retry: false,
      queryFn: async () => { throw error } })).rejects.toBe(error)
    expect(client.getQueryData(liveOptions.queryKey)).toEqual({ active_count: 5 })
    client.clear()
  })
})
