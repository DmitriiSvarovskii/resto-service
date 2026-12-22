import { currentLanguage, tr, num } from '../../i18n'
import { memo, useLayoutEffect, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, List, Plus } from 'lucide-react'
import { BottomSheet, IconButton, Notice } from '../../components/ui'
import { offer, rupees, type Product, type Section } from './model'

import { ProductImage } from '../../components/ProductImage'
import { useBasket } from '../cart/useCart'
import { Stepper } from '../cart/Cart'
import type { Line } from '../cart/model'

type CardProps = Pick<ReturnType<typeof useBasket>, 'open' | 'write'> & {
  product: Product; eager: boolean; language: string; line?: Line; count: number
}

const ProductCard = memo(function ProductCard({ product, eager, line, count, open, write }: CardProps) {
  const simple = !product.modifier_groups.length && (!count || (line && !line.selected_modifiers.length))
  const details = () => open({ product: product.id })
  const price = simple && line && !line.is_available ? null : offer(product)
  return <article>
    <button className="inspect" aria-label={product.name} onClick={details} />
    <div className="photo">
      <ProductImage key={product.image_url} product={product} size={672} eager={eager} />
      {simple && line ? <Stepper value={line.quantity} disabled={!price || !line.is_available}
        change={delta => write({ line, delta })} /> : <>
        {!!count && <button className="variants" aria-label={tr('menu.inCart', { name: product.name })}
          onClick={() => open({ variants: product.id })}>
          {num(count)}
        </button>}
        {price && <IconButton label={tr('menu.add', { name: product.name })} className="add"
          onClick={simple ? () => write({ product, add: product.id, quantity: 1, ids: [] }) : details}>
          <Plus size={22} />
        </IconButton>}
      </>}
    </div>
    <div className="price">{price ?? rupees(product.price)}</div>
    <p>{product.name}</p>
    {product.weight != null && <small>{tr('menu.weight', { weight: num(product.weight) })}</small>}
    {!price && <small>{tr('menu.notNow')}</small>}
  </article>
})

function Outline({ rows, select }: { rows: Section[]; select: (id: string) => void }) {
  const [collapsed, setCollapsed] = useState(new Set<string>())
  let hiddenBelow = Infinity
  return <ul className="contents-list">
    {rows.map((row, i) => {
      if (row.depth > hiddenBelow) return null
      hiddenBelow = collapsed.has(row.id) ? row.depth : Infinity
      return <li key={row.id} style={{ paddingLeft: Math.min(4, row.depth) * 12 }}>
        <button onClick={() => select(row.id)}>{row.name}</button>
        {rows[i + 1]?.depth > row.depth && <IconButton label={tr('menu.children', { name: row.name })}
          aria-expanded={!collapsed.has(row.id)} onClick={() => {
            const next = new Set(collapsed)
            if (next.has(row.id)) next.delete(row.id)
            else next.add(row.id)
            setCollapsed(next)
          }}><ChevronDown size={18} /></IconButton>}
      </li>
    })}
  </ul>
}

const motion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'

const CategoryNavigation = memo(function CategoryNavigation({ rows }: { rows: Section[]; language: string }) {
  const roots = useMemo(() => rows.filter(row => !row.depth), [rows])
  const [active, activate] = useState(roots[0].id)
  const [open, show] = useState(false)
  const close = useCallback(() => show(false), [])
  const nav = useRef<HTMLElement>(null)
  const rail = useRef<HTMLDivElement>(null)
  const destination = useRef<string | null>(null)

  useEffect(() => {
    const bar = nav.current!
    const scroller = bar.closest('main')!
    const nodes = roots.map(row => document.getElementById(row.id)!)
    let frame = 0
    let timeout = 0
    function measure() {
      if (destination.current || !scroller.clientHeight) return
      const top = scroller.getBoundingClientRect().top + bar.offsetHeight + 4
      const bottom = scroller.scrollTop > 0 &&
        scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2
      let index = 0
      while (index + 1 < nodes.length && nodes[index + 1].getBoundingClientRect().top <= top) index++
      activate(roots[bottom ? roots.length - 1 : index].id)
    }
    function finish() { destination.current = null; measure() }
    function scroll() {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(measure)
      clearTimeout(timeout)
      timeout = window.setTimeout(finish, 140)
    }
    const observer = new ResizeObserver(scroll)
    observer.observe(scroller)
    observer.observe(bar)
    observer.observe(bar.parentElement!)
    scroller.addEventListener('scroll', scroll)
    scroller.addEventListener('touchstart', finish)
    scroller.addEventListener('wheel', finish)
    scroll()
    return () => {
      observer.disconnect()
      scroller.removeEventListener('scroll', scroll)
      scroller.removeEventListener('touchstart', finish)
      scroller.removeEventListener('wheel', finish)
      cancelAnimationFrame(frame)
      clearTimeout(timeout)
    }
  }, [roots])

  useEffect(() => {
    const strip = rail.current!
    const tab = strip.querySelector<HTMLElement>('[aria-current="true"]')
    if (!tab) return
    strip.scrollTo({ left: tab.offsetLeft - (strip.clientWidth - tab.offsetWidth) / 2, behavior: motion() })
  }, [active, roots])

  function select(id: string) {
    close()
    const root = rows.find(row => row.id === id)?.root
    if (!root) return
    activate(root)
    requestAnimationFrame(() => {
      const bar = nav.current
      const card = document.getElementById(id)
      const main = bar?.closest('main')
      if (!bar || !card || !main) return
      const target = main.scrollTop + card.getBoundingClientRect().top -
        main.getBoundingClientRect().top - bar.offsetHeight
      if (Math.abs(Math.min(main.scrollHeight - main.clientHeight, target) - main.scrollTop) > 1) {
        destination.current = id
        main.scrollTo({ top: target, behavior: motion() })
      }
    })
  }
  return <nav ref={nav} aria-label={tr('menu.categories')}>
    <div className="rail" ref={rail}>
      {roots.map(row => <button key={row.id} aria-current={row.id === active}
        onClick={() => select(row.id)}><span>{row.name}</span></button>)}
    </div>
    <IconButton label={tr('menu.outline')} onClick={() => show(true)}><List /></IconButton>
    {open && <BottomSheet title={tr('menu.title')} close={close}><Outline rows={rows} select={select} /></BottomSheet>}
  </nav>
})

export function Catalog({ rows: fresh, visible = true }: { rows?: Section[]; visible?: boolean }) {
  const { data, open, write } = useBasket()
  const language = currentLanguage()
  const byProduct = useMemo(() => {
    const result = new Map<string, { line?: Line; count: number }>()
    for (const line of data?.items ?? []) {
      const previous = result.get(line.product_id)
      result.set(line.product_id, { line: previous ? undefined : line, count: (previous?.count ?? 0) + line.quantity })
    }
    return result
  }, [data?.items])
  // Retain navigation and the open outline, never labels from the previous language.
  const [outline, remember] = useState<Section[]>([])
  useLayoutEffect(() => {
    if (fresh) remember(fresh.map(row => ({ ...row, name: '…', products: [] })))
  }, [fresh])
  const rows = fresh ?? outline
  const available = useMemo(() => rows.some(row => row.products.some(product => offer(product) !== null)), [rows])
  const first = useMemo(() => {
    const ids = new Set<string>()
    for (const row of rows) {
      for (const product of row.products) {
        if (product.image_url) ids.add(product.id)
        if (ids.size === 2) return ids
      }
    }
    return ids
  }, [rows])
  if (!rows.length) return fresh ? <Notice>{tr('menu.empty')}</Notice> : null
  return <div className="catalog">
    <CategoryNavigation language={language} rows={rows} />
    {fresh && !available && <Notice>{tr('menu.empty')}</Notice>}
    {rows.map(row => <section key={row.id} id={row.id} className="pad">
      {row.depth ? <h3>{row.name}</h3> : <h2>{row.name}</h2>}
      {!!row.products.length && <div className="products grid grid-cols-2">
        {row.products.map(product => <ProductCard key={product.id} product={product} eager={visible && first.has(product.id)}
          language={language} open={open} write={write} line={byProduct.get(product.id)?.line}
          count={byProduct.get(product.id)?.count ?? 0} />)}
      </div>}
    </section>)}
  </div>
}
