import { Button, Input, Switch } from '@/components/ui'
import { tr, num } from '@/i18n'
import { integer, text } from '@/features/catalog/model'
import type { Area } from './model'

export type AreaDraft = Omit<Area, 'sort_order'> & { sort_order: string }

export function areaDrafts(areas: Area[]): AreaDraft[] {
  return areas.map(area => ({ ...area, sort_order: String(area.sort_order) }))
}

export function validArea(row: AreaDraft) {
  return [row.name_ru, row.name_en].every(name => name.trim() && text(200).safeParse(name).success)
    && integer(row.sort_order) && integer(row.fee, 0, 100000)
}

export function Delivery({ values, update, areas, change, disabled }: {
  values: Record<string, string>; update: (patch: Record<string, string>) => void
  areas: AreaDraft[]; change: (rows: AreaDraft[]) => void; disabled: boolean
}) {
  const byArea = values.delivery_pricing_mode === 'AREA'
  function set(i: number, patch: Partial<AreaDraft>) {
    change(areas.map((row, index) => i === index ? { ...row, ...patch } : row))
  }
  return <fieldset className="delivery-options" disabled={disabled}>
    <div className="line">{tr('settings.deliveryOrders')}
      <Switch type="button" aria-label={tr('settings.deliveryOrders')} checked={values.delivery_enabled === 'true'}
        onCheckedChange={on => update({ delivery_enabled: String(on) })} />
    </div>
    <label>{tr('area.mode')}
      <select className="field" value={values.delivery_pricing_mode}
        onChange={e => update({ delivery_pricing_mode: e.target.value })}>
        <option value="FIXED">{tr('area.fixed')}</option>
        <option value="AREA">{tr('area.byArea')}</option>
      </select>
    </label>
    {!byArea && areas.length > 0 && <p>{tr('area.preserved')}</p>}
    {byArea && <>
      {areas.map((row, i) => <fieldset className="area-card" key={row.id ?? i}>
        <div className="line"><strong>{tr('area.label')} · {num(i + 1)}</strong>
          {row.id === null && <button type="button" className="link"
            onClick={() => change(areas.filter((_, index) => i !== index))}>{tr('area.discard')}</button>}
        </div>
        <label>{tr('area.ru')}<Input maxLength={200} value={row.name_ru}
          onChange={e => set(i, { name_ru: e.target.value })} /></label>
        <label>{tr('area.en')}<Input maxLength={200} value={row.name_en}
          onChange={e => set(i, { name_en: e.target.value })} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label>{tr('settings.deliveryFee')}<Input inputMode="numeric" value={row.fee}
            onChange={e => set(i, { fee: e.target.value })} /></label>
          <label>{tr('catalog.displayOrder')}<Input inputMode="numeric" value={row.sort_order}
            onChange={e => set(i, { sort_order: e.target.value })} /></label>
        </div>
        <div className="line">{tr('area.active')}
          <Switch type="button" aria-label={tr('area.active') + ' · ' + (row.name_en || num(i + 1))}
            checked={row.is_active} onCheckedChange={on => set(i, { is_active: on })} />
        </div>
      </fieldset>)}
      <Button type="button" className="outline-btn" onClick={() => change([...areas, {
        id: null, name_ru: '', name_en: '', fee: '', is_active: true, sort_order: String(areas.length),
      }])}>{tr('area.add')}</Button>
      {!areas.some(area => area.is_active) && <p className="notice warning">{tr('errors.ACTIVE_AREA_REQUIRED')}</p>}
    </>}
  </fieldset>
}
