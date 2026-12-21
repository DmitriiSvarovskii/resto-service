import { Coverage } from '@/features/content/Translations'
import { tr, num } from '@/i18n'
import { useState } from 'react'
import { ChevronDown, ChevronRight, Pencil, Plus } from 'lucide-react'
import { Button } from '@/components/ui'
import { State } from '@/components/State'
import { useCatalog } from './Catalog'
import { tree } from './model'

export function Categories() {
  const { categories, rows, names, edit, modal, notice } = useCatalog()
  const [collapsed, fold] = useState(new Set<string>())
  function toggle(id: string) {
    const next = new Set(collapsed)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    fold(next)
  }
  return <section className="catalog panel">
    <div className="panel-head">
      <h2>{tr('catalog.menuStructure')}</h2>
      <Button disabled={!categories.data} onClick={() => edit({ kind: 'categories' })}><Plus />{tr('catalog.addCategory')}</Button>
    </div>
    {notice}
    {categories.error || !categories.data ? <State error={categories.error} retry={categories.refetch} /> :
      !rows.length ? <State text={tr('catalog.noCategoriesYet')} /> :
      tree(rows, collapsed).map(({ row, depth, branch }) =>
        <article className="category-row" key={row.id}>
          <div className="tree-line" style={{ paddingLeft: 'min(' + depth * 18 + 'px, 18%)' }}>
            {branch ? <button className="icon" aria-expanded={!collapsed.has(row.id)}
              aria-label={tr('catalog.subcategories', { value: row.name })} onClick={() => toggle(row.id)}>
              {collapsed.has(row.id) ? <ChevronRight /> : <ChevronDown />}</button> : <span className="twig" />}
            <div><b>{row.name}</b><Coverage item={row} />
              <p>{row.parent_id ? tr('catalog.depth', { level: num(depth + 1), parent: names.get(row.parent_id) ?? '—' }) : tr('catalog.topLevelCategory')}</p>
            </div>
          </div>
          <div className="catalog-actions">
            <span>{tr('catalog.sortOrder')} {num(row.sort_order)}</span>
            <span className={'badge ' + (row.is_active ? 'success' : 'warning')}>{row.is_active ? tr('catalog.active') : tr('catalog.inactive')}</span>
            <button className="icon" title={tr('catalog.addSubcategory')} aria-label={tr('catalog.addSubcategoryLabel', { value: row.name })}
              onClick={() => edit({ kind: 'categories', parent: row.id })}><Plus /></button>
            <button className="icon" title={tr('catalog.edit')} aria-label={tr('catalog.editLabel', { value: row.name })}
              onClick={() => edit({ kind: 'categories', item: row })}><Pencil /></button>
          </div>
        </article>)}
    {modal}
  </section>
}
