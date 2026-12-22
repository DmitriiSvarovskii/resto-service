import { Coverage } from '@/features/content/Translations'
import { tr, num, locale } from '@/i18n'
import { grams } from '@/i18n/format'
import { CatalogToggle } from './CatalogToggle'
import { useSearchParams } from 'react-router-dom'
import { memo, useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Plus, RefreshCw, Search } from 'lucide-react'
import { Button, Input } from '@/components/ui'
import { State } from '@/components/State'
import { get } from '@/features/auth/session'
import { rupees } from '@/utils'
import { Options, Photo } from './Editor'
import type { ProductPage, SavedProduct } from './model'
import { useCatalog } from './Catalog'

const empty = { category_id: '', search: '', is_active: '', is_available: '' }

type RowProps = Pick<ReturnType<typeof useCatalog>, 'edit' | 'notify'> & {
  item: SavedProduct; eager: boolean; category?: string; language: string
}

// Draft search input and other rows' mutations should not rebuild every dish.
const ProductRow = memo(function ProductRow({ item, eager, category, edit, notify }: RowProps) {
  return <article className="product-row">
    <div className="dish"><Photo list eager={eager} key={item.image_url} url={item.image_url} />
      <div><b>{item.name}</b><Coverage item={item} /><p>{category}{item.weight && ' · ' + grams(item.weight)}</p></div>
    </div>
    <div><b>{rupees(item.price)}</b><p>{tr('catalog.sortOrder')} {num(item.sort_order)}</p></div>
    <span className={'badge ' + (item.is_active ? 'success' : 'warning')}>{item.is_active ? tr('catalog.activeDish') : tr('catalog.inactiveLabel')}</span>
    <div className="catalog-actions">
      <CatalogToggle row={item} notify={notify} onEdit={() => edit({ kind: 'products', item })} />
    </div>
  </article>
})

export function Products() {
  const { categories, rows, names, edit, modal, notice, notify } = useCatalog()
  const [search, setSearch] = useSearchParams()
  const [filters, setFilters] = useState(() => ({
    ...empty, is_active: search.get('is_active') === 'true' ? 'true' : '',
    is_available: search.get('is_available') === 'false' ? 'false' : '',
  }))
  const [draft, setDraft] = useState('')
  const [page, setPage] = useState(1)
  const params = {
    page, page_size: 20, category_id: filters.category_id || undefined,
    search: filters.search || undefined, is_active: filters.is_active || undefined,
    is_available: filters.is_available || undefined,
  }
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['products', 'list', params], staleTime: 0, gcTime: 120_000,
    queryFn: ({ signal }) => get<ProductPage>('/products', signal, params),
  })
  function filter(changes: Partial<typeof empty>) {
    if (search.size) setSearch({}, { replace: true })
    setFilters({ ...filters, ...changes })
    setPage(1)
  }
  useEffect(() => {
    if (data && !isFetching && page > Math.max(1, data.total_pages)) setPage(Math.max(1, data.total_pages))
  }, [page, data, isFetching])
  return <section className="catalog panel">
    <div className="panel-head">
      <form className="number-search" onSubmit={event => {
        event.preventDefault()
        filter({ search: draft.trim() })
      }}>
        <Input aria-label={tr('catalog.searchByName')} placeholder={tr('catalog.dishName')} type="search" value={draft}
          onChange={event => {
            const value = event.target.value
            if (Array.from(value.trim()).length > 200) return
            setDraft(value)
            if (!value) filter({ search: '' })
          }} />
        <button className="icon" aria-label={tr('catalog.search')}><Search /></button>
      </form>
      <Button disabled={!rows.length} onClick={() => edit({ kind: 'products' })}><Plus />{tr('catalog.addDish')}</Button>
    </div>
    <div className="filters">
      <select className="field" aria-label={tr('catalog.category')} value={filters.category_id}
        onChange={event => filter({ category_id: event.target.value })}>
        <option value="">{tr('catalog.allCategories')}</option><Options rows={rows} />
      </select>
      <select className="field" aria-label={tr('catalog.activity')} value={filters.is_active}
        onChange={event => filter({ is_active: event.target.value })}>
        <option value="">{tr('catalog.anyActivity')}</option><option value="true">{tr('catalog.activeLabel')}</option><option value="false">{tr('catalog.inactivePlural')}</option>
      </select>
      <select className="field" aria-label={tr('catalog.availability')} value={filters.is_available}
        onChange={event => filter({ is_available: event.target.value })}>
        <option value="">{tr('catalog.anyAvailability')}</option><option value="true">{tr('catalog.availableLabel')}</option><option value="false">{tr('catalog.soldOut')}</option>
      </select>
      <button className="link" onClick={() => { filter(empty); setDraft('') }}>{tr('catalog.reset')}</button>
      <Button className="outline-btn" disabled={isFetching} onClick={() => { refetch(); categories.refetch() }}>
        <RefreshCw /> {tr('catalog.refresh')}
      </Button>
    </div>
    {notice}
    {categories.error || !categories.data ? <State error={categories.error} retry={categories.refetch} /> :
      error || !data ? <State error={error} retry={refetch} /> : <>
        {!rows.length ? <State text={tr('catalog.createAMenuCategoryFirst')} /> :
          !data.items.length ? <State text={tr('catalog.noDishesFound')} /> :
          data.items.map((item, index) => <ProductRow eager={index < 4} key={item.id} item={item} category={names.get(item.category_id)}
            language={locale()} edit={edit} notify={notify} />)}
        {(data.total > 0 || page > 1) && <footer><span>{tr('catalog.total')} {num(data.total)}</span>
          <Button className="outline-btn" disabled={page === 1} onClick={() => setPage(page - 1)}>{tr('catalog.back')}</Button>
          {page <= data.total_pages ? tr('orders.page', { page: num(page), pages: num(data.total_pages) }) : tr('catalog.noEntries')}
          <Button className="outline-btn" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>{tr('catalog.next')}</Button>
        </footer>}
      </>}
    {modal}
  </section>
}
