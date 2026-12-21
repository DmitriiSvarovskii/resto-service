import { tr, num } from '../../i18n'
import { useLayoutEffect, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, List, Plus } from 'lucide-react'
import { BottomSheet, IconButton, Notice } from '../../components/ui'
import { offer, rupees, sections, type Menu, type Product, type Section } from './model'

import { ProductImage } from '../../components/ProductImage'
import { useBasket } from '../cart/useCart'
import { LineStepper } from '../cart/Cart'

function ProductCard({ product, eager }: { product: Product; eager: boolean }) {
  const price = offer(product)
  const cart = useBasket()
  const lines = cart.data?.items.filter(row => row.product_id === product.id) ?? []
  const simple = !product.modifier_groups.length && lines.length <= 1 && !lines[0]?.selected_modifiers.length
  const details = () => cart.open({ product: product.id })
  return <article>
    <button className="inspect" aria-label={product.name} onClick={details} />
    <div className="photo">
      <ProductImage key={product.image_url} product={product} eager={eager} />
      {simple && lines[0] ? <LineStepper line={lines[0]} /> : <>
        {!!lines.length && <button className="variants" aria-label={tr('menu.inCart', { name: product.name })}
          onClick={() => cart.open({ variants: product.id })}>
          {num(lines.reduce((sum, row) => sum + row.quantity, 0))}
        </button>}
        {price && <IconButton label={tr('menu.add', { name: product.name })} className="add"
          onClick={simple ? () => cart.write({ add: product.id, quantity: 1, ids: [] }) : details}>
          <Plus size={22} />
        </IconButton>}
      </>}
    </div>
    <div className="price">{price ?? rupees(product.price)}</div>
    <p>{product.name}</p>
    {product.weight != null && <small>{tr('menu.weight', { weight: num(product.weight) })}</small>}
    {!price && <small>{tr('menu.notNow')}</small>}
  </article>
}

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

function CategoryNavigation({ rows }: { rows: Section[] }) {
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
}

export function Catalog({ menu }: { menu?: Menu }) {
  const fresh = useMemo(() => menu && sections(menu), [menu])
  // Retain navigation and the open outline, never labels from the previous language.
  const [outline, remember] = useState<Section[]>([])
  useLayoutEffect(() => {
    if (fresh) remember(fresh.map(row => ({ ...row, name: '…', products: [] })))
  }, [fresh])
  const rows = fresh ?? outline
  if (!rows.length) return menu ? <Notice>{tr('menu.empty')}</Notice> : null
  const available = rows.some(row => row.products.some(product => offer(product) !== null))
  return <div className="catalog">
    <CategoryNavigation rows={rows} />
    {menu && !available && <Notice>{tr('menu.empty')}</Notice>}
    {rows.map((row, index) => <section key={row.id} id={row.id} className="pad">
      {row.depth ? <h3>{row.name}</h3> : <h2>{row.name}</h2>}
      {!!row.products.length && <div className="products grid grid-cols-2">
        {row.products.map((product, i) => <ProductCard key={product.id} product={product} eager={index === 0 && i < 4} />)}
      </div>}
    </section>)}
  </div>
}
