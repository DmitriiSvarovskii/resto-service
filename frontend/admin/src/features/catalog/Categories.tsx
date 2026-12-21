import { Coverage } from '@/features/content/Translations'
import { tr, num } from '@/i18n'
import { useState } from 'react'
import { ChevronDown, ChevronRight, Pencil, Plus } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/http'
import { patch } from '@/features/auth/session'
import { exclusive } from '@/utils'
import { Button, Switch } from '@/components/ui'
import { State } from '@/components/State'
import { useCatalog } from './Catalog'
import { tree, invalidate, type Category } from './model'

export function Categories() {
  const { categories, rows, names, edit, modal, notice, notify } = useCatalog()
  const client = useQueryClient()
  const [pending, setPending] = useState<string>()
  const [guard] = useState(exclusive)

  function setActive(row: Category, active: boolean) {
    return guard(async () => {
      if (!active && !window.confirm(tr('catalog.deactivateThisCategoryAllItsSubcategories'))) return
      setPending(row.id)
      notify(undefined)
      try {
        const updated = await patch<Category>('/categories/' + row.id, { is_active: active }, row)
        client.setQueryData<Category[]>(['categories'], current =>
          current?.map(item => item.id === row.id ? updated : item))
        notify({ text: 'catalog.categorySaved' })
        await invalidate(client, true)
      } catch (err) {
        if (err instanceof ApiError && (err.uncertain || err.status === 409 || err.status === 404)) {
          await invalidate(client, true)
        }
        notify({ error: true, text: err instanceof ApiError ? err.message : 'catalog.couldNotChangeAvailability' })
      } finally { setPending(undefined) }
    })
  }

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
            <Switch aria-label={tr('catalog.categoryActivity', { name: row.name })} checked={row.is_active}
              disabled={!!pending} aria-busy={pending === row.id} onCheckedChange={active => setActive(row, active)} />
            <button className="icon" title={tr('catalog.addSubcategory')} aria-label={tr('catalog.addSubcategoryLabel', { value: row.name })}
              onClick={() => edit({ kind: 'categories', parent: row.id })}><Plus /></button>
            <button disabled={pending === row.id} className="icon" title={tr('catalog.edit')} aria-label={tr('catalog.editLabel', { value: row.name })}
              onClick={() => edit({ kind: 'categories', item: row })}><Pencil /></button>
          </div>
        </article>)}
    {modal}
  </section>
}
