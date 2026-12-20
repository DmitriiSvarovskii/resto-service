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
      <h2>Структура меню</h2>
      <Button disabled={!categories.data} onClick={() => edit({ kind: 'categories' })}><Plus />Добавить категорию</Button>
    </div>
    {notice}
    {categories.error || !categories.data ? <State error={categories.error} retry={categories.refetch} /> :
      !rows.length ? <State text="Категорий пока нет" /> :
      tree(rows, collapsed).map(({ row, depth, branch }) =>
        <article className="category-row" key={row.id}>
          <div className="tree-line" style={{ paddingLeft: 'min(' + depth * 18 + 'px, 18%)' }}>
            {branch ? <button className="icon" aria-expanded={!collapsed.has(row.id)}
              aria-label={'Подкатегории · ' + row.name} onClick={() => toggle(row.id)}>
              {collapsed.has(row.id) ? <ChevronRight /> : <ChevronDown />}</button> : <span className="twig" />}
            <div><b>{row.name}</b>
              <p>{row.parent_id ? 'Уровень ' + (depth + 1) + ' · ' + names.get(row.parent_id) : 'Корневая категория'}</p>
            </div>
          </div>
          <div className="catalog-actions">
            <span>Порядок {row.sort_order}</span>
            <span className={'badge ' + (row.is_active ? 'success' : 'warning')}>{row.is_active ? 'Активна' : 'Неактивна'}</span>
            <button className="icon" title="Добавить подкатегорию" aria-label={'Добавить подкатегорию · ' + row.name}
              onClick={() => edit({ kind: 'categories', parent: row.id })}><Plus /></button>
            <button className="icon" title="Изменить" aria-label={'Изменить · ' + row.name}
              onClick={() => edit({ kind: 'categories', item: row })}><Pencil /></button>
          </div>
        </article>)}
    {modal}
  </section>
}
