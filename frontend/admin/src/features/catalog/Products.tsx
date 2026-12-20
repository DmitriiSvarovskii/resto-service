import { ApiError } from '@/api/http'
import { useSearchParams } from 'react-router-dom'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, RefreshCw, Search } from 'lucide-react'
import { Button, Input, Switch } from '@/components/ui'
import { State } from '@/components/State'
import { get, patch } from '@/features/auth/session'
import { exclusive, rubles } from '@/utils'
import { Options, Photo } from './Editor'
import { availability, invalidate, type Product, type ProductPage } from './model'
import { useCatalog } from './Catalog'

const empty = { category_id: '', search: '', is_active: '', is_available: '' }

export function Products() {
  const { categories, rows, names, edit, modal, notice, notify } = useCatalog()
  const [search, setSearch] = useSearchParams()
  const [filters, setFilters] = useState(() => ({
    ...empty, is_active: search.get('is_active') === 'true' ? 'true' : '',
    is_available: search.get('is_available') === 'false' ? 'false' : '',
  }))
  const [draft, setDraft] = useState('')
  const [page, setPage] = useState(1)
  const [pending, setPending] = useState<string>()
  const [guard] = useState(exclusive)
  const client = useQueryClient()
  const params = {
    page, page_size: 20, category_id: filters.category_id || undefined,
    search: filters.search || undefined, is_active: filters.is_active || undefined,
    is_available: filters.is_available || undefined,
  }
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['products', 'list', params],
    queryFn: ({ signal }) => get<ProductPage>('/products', signal, params),
  })
  function filter(changes: Partial<typeof empty>) {
    if (search.size) setSearch({}, { replace: true })
    setFilters({ ...filters, ...changes })
    setPage(1)
  }
  function toggle(item: Product) {
    return guard(async () => {
      setPending(item.id)
      notify(undefined)
      try {
        const { path, body } = availability(item.id, !item.is_available)
        const updated = await patch<Product>(path, body, item)
        client.setQueriesData<ProductPage>({ queryKey: ['products', 'list'] }, previous =>
          previous && { ...previous, items: previous.items.map(row => row.id === item.id ? updated : row) })
        notify({ text: updated.name + (updated.is_available ? ' · Доступно для заказа' : ' · В стоп-листе') })
        await invalidate(client, false)
      } catch (err) {
        if (err instanceof ApiError && (err.uncertain || err.status === 409 || err.status === 404)) {
          void invalidate(client, false)
        }
        notify({ text: err instanceof ApiError ? err.message : 'Не удалось изменить доступность', error: true })
      } finally { setPending(undefined) }
    })
  }
  return <section className="catalog panel">
    <div className="panel-head">
      <form className="number-search" onSubmit={event => {
        event.preventDefault()
        filter({ search: draft.trim() })
      }}>
        <Input aria-label="Поиск по названию" placeholder="Название блюда" type="search" value={draft}
          onChange={event => {
            const value = event.target.value
            if (Array.from(value.trim()).length > 200) return
            setDraft(value)
            if (!value) filter({ search: '' })
          }} />
        <button className="icon" aria-label="Найти"><Search /></button>
      </form>
      <Button disabled={!rows.length || !!pending} onClick={() => edit({ kind: 'products' })}><Plus />Добавить блюдо</Button>
    </div>
    <div className="filters">
      <select className="field" aria-label="Категория" value={filters.category_id}
        onChange={event => filter({ category_id: event.target.value })}>
        <option value="">Все категории</option><Options rows={rows} />
      </select>
      <select className="field" aria-label="Активность" value={filters.is_active}
        onChange={event => filter({ is_active: event.target.value })}>
        <option value="">Любая активность</option><option value="true">Активные</option><option value="false">Неактивные</option>
      </select>
      <select className="field" aria-label="Доступность" value={filters.is_available}
        onChange={event => filter({ is_available: event.target.value })}>
        <option value="">Любая доступность</option><option value="true">Доступные</option><option value="false">В стоп-листе</option>
      </select>
      <button className="link" onClick={() => { filter(empty); setDraft('') }}>Сбросить</button>
      <Button className="outline-btn" disabled={isFetching} onClick={() => { refetch(); categories.refetch() }}>
        <RefreshCw /> Обновить
      </Button>
    </div>
    {notice}
    {categories.error || !categories.data ? <State error={categories.error} retry={categories.refetch} /> :
      error || !data ? <State error={error} retry={refetch} /> : <>
        {!rows.length ? <State text="Сначала создайте категорию меню" /> :
          !data.items.length ? <State text="Блюда не найдены" /> :
          data.items.map(item => <article key={item.id} className="product-row">
            <div className="dish"><Photo key={item.image_url} url={item.image_url} />
              <div><b>{item.name}</b><p>{names.get(item.category_id)}{item.weight && ' · ' + item.weight + ' г'}</p></div>
            </div>
            <div><b>{rubles(item.price)}</b><p>Порядок {item.sort_order}</p></div>
            <span className={'badge ' + (item.is_active ? 'success' : 'warning')}>{item.is_active ? 'Активно' : 'Неактивно'}</span>
            <div className="catalog-actions">
              <span>Доступно для заказа</span>
              <Switch aria-label={'Доступно для заказа · ' + item.name} checked={item.is_available}
                disabled={!!pending} aria-busy={pending === item.id} onCheckedChange={() => toggle(item)} />
              <button className="icon" disabled={!!pending} title="Изменить" aria-label={'Изменить · ' + item.name}
                onClick={() => edit({ kind: 'products', item })}><Pencil /></button>
            </div>
          </article>)}
        {(data.total > 0 || page > 1) && <footer><span>Всего: {data.total}</span>
          <Button className="outline-btn" disabled={page === 1} onClick={() => setPage(page - 1)}>Назад</Button>
          {page <= data.total_pages ? page + ' / ' + data.total_pages : 'Нет записей'}
          <Button className="outline-btn" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>Далее</Button>
        </footer>}
      </>}
    {modal}
  </section>
}
