import { expect, it } from 'vitest'
import { modes } from '../restaurant/Restaurant'
import { offer, rubles, sections, type Category, type Product } from './model'

const dish: Product = {
  id: 'p', name: 'Пицца', category_id: 'leaf', weight: null, image_url: null,
  price: '540', is_available: true, modifier_groups: [],
}
const leaf: Category = { id: 'leaf', name: 'Меню', children: [], products: [dish, dish] }

it('retains the ancestor path, drops empty branches and never duplicates dishes', () => {
  const child = { ...leaf, id: 'child', children: [leaf], products: [] }
  const root = { ...leaf, id: 'root', children: [child], products: [dish] }
  const rows = sections({ categories: [{ ...root, id: 'empty', children: [] }, root] })
  expect(rows.map(row => [row.id, row.depth, row.root, row.products.length])).toEqual([
    ['root', 0, 'root', 0], ['child', 1, 'root', 0], ['leaf', 2, 'root', 1],
  ])
})

it('supports deep category branches without recursion', () => {
  let branch = leaf
  for (let i = 0; i < 1000; i++) branch = { ...leaf, id: String(i), products: [], children: [branch] }
  expect(sections({ categories: [branch] }).at(-1)?.depth).toBe(1000)
})

it('formats whole rubles without rounding', () => {
  expect(rubles('257000100000').replace(/[\u00a0\u202f]/g, ' ')).toBe('257 000 100 000 ₽')
  expect(() => rubles('9.9')).toThrow()
})

it('includes the cheapest available mandatory options and detects impossible choices', () => {
  const group = { id: 'g', name: 'Соус', min_selections: 1, max_selections: 2, modifiers: [
    { id: 'a', name: 'A', is_available: false, price_delta: '0' }, { id: 'b', name: 'B', is_available: true, price_delta: '60' },
  ] }
  expect(offer({ ...dish, modifier_groups: [group] })).toBe('от ' + rubles('600'))
  expect(offer({ ...dish, modifier_groups: [{ ...group, min_selections: 2 }] })).toBeNull()
  expect(offer({ ...dish, is_available: false })).toBeNull()
})

it('offers only the configured fulfillment methods', () => {
  expect(modes({ delivery_enabled: true, dine_in_enabled: true })).toEqual(['DELIVERY', 'DINE_IN'])
  expect(modes({ delivery_enabled: false, dine_in_enabled: true })).toEqual(['DINE_IN'])
  expect(modes({ delivery_enabled: true, dine_in_enabled: false })).toEqual(['DELIVERY'])
  expect(modes({ delivery_enabled: false, dine_in_enabled: false })).toEqual([])
})
