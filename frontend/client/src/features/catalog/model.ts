import { tr, locale } from '../../i18n'
export interface Product {
  id: string
  category_id: string
  name: string
  description?: string | null
  weight: number | null
  image_url: string | null
  price: string
  is_available: boolean
  modifier_groups: {
    id: string
    name: string
    min_selections: number
    max_selections: number
    modifiers: { id: string; name: string; is_available: boolean; price_delta: string }[]
  }[]
}

export interface Category {
  id: string
  name: string
  children: Category[]
  products: Product[]
}

export interface Menu { categories: Category[] }
export interface Section {
  id: string
  name: string
  depth: number
  root: string
  parent?: string
  products: Product[]
}

export function sections(menu: Menu): Section[] {
  type Node = { category: Category; root: string; depth: number; parent?: string }
  const stack: Node[] = menu.categories.map(category => ({ category, root: category.id, depth: 0 })).reverse()
  const seen = new Set<string>()
  const dishes = new Set<string>()
  const rows: Section[] = []
  while (stack.length) {
    const { category, root, depth, parent } = stack.pop()!
    const { id, name, children } = category
    if (seen.has(id)) continue
    seen.add(id)
    const products = category.products.filter(product => {
      if (product.category_id !== id || dishes.has(product.id)) return false
      dishes.add(product.id)
      return true
    })
    rows.push({ id, name, root, depth, parent, products })
    for (let i = children.length - 1; i >= 0; i--) {
      stack.push({ category: children[i], root, depth: depth + 1, parent: id })
    }
  }
  const keep = new Set<string>()
  for (let i = rows.length - 1; i >= 0; i--) {
    const row = rows[i]
    if (row.products.length || keep.has(row.id)) {
      keep.add(row.id)
      if (row.parent) keep.add(row.parent)
    }
  }
  return rows.filter(row => keep.has(row.id))
}

const money = new Map<string, Intl.NumberFormat>()

export function rupees(value: string | bigint) {
  const language = locale()
  const formatter = money.get(language) ?? new Intl.NumberFormat(language, {
    style: 'currency', currency: 'INR', currencyDisplay: 'narrowSymbol',
    minimumFractionDigits: 0, maximumFractionDigits: 0,
  })
  money.set(language, formatter)
  return formatter.formatToParts(BigInt(value)).map(part => part.type === 'currency' ? '₹' : part.value).join('')
}

// Preserve the original import for existing consumers.
export { rupees as rubles }

export function offer(product: Product) {
  let price = BigInt(product.price)
  let count = 0
  for (const group of product.modifier_groups) {
    const min = group.min_selections
    if (!min) continue
    count += min
    const options = group.modifiers.filter(m => m.is_available).map(m => BigInt(m.price_delta))
    if (options.length < min || min > group.max_selections || count > 256) return null
    options.sort((a, b) => a < b ? -1 : a > b ? 1 : 0)
    for (const extra of options.slice(0, min)) price += extra
  }
  return product.is_available ? (price > BigInt(product.price) ? tr('menu.from', { price: rupees(price) }) : rupees(price)) : null
}
