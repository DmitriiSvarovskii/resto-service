import type { Translations } from '@/features/content/model'
import { msg } from '@/i18n'
import { z } from 'zod'
import type { QueryClient } from '@tanstack/react-query'

interface Entry {
  id: string
  translations?: Translations
  name: string
  description: string | null
  sort_order: number
  is_active: boolean
}
export interface Category extends Entry { parent_id: string | null }
export interface Product extends Entry {
  image_url: string | null
  category_id: string
  price: string
  weight: number | null
  is_available: boolean
}
export type Editor = { kind: 'categories'; item?: Category; parent?: string }
  | { kind: 'products'; item?: Product }
export type SavedProduct = Product & { updated_at: string }
export type SavedCategory = Category & { updated_at: string }
export interface ProductPage { items: SavedProduct[]; total: number; total_pages: number }

// Keep the API's sibling order. Skip an entire subtree for parent selection.
export function tree<T extends Category>(rows: T[], collapsed = new Set<string>(), exclude?: string) {
  const children = new Map<string | null, T[]>()
  for (const row of rows) {
    const siblings = children.get(row.parent_id) ?? []
    siblings.push(row)
    children.set(row.parent_id, siblings)
  }
  const stack = (children.get(null) ?? []).map(row => ({ row, depth: 0 })).reverse()
  const result: { row: T; depth: number; branch: boolean }[] = []
  while (stack.length) {
    const { row, depth } = stack.pop()!
    if (row.id === exclude) continue
    const nested = children.get(row.id) ?? []
    result.push({ row, depth, branch: !!nested.length })
    if (!collapsed.has(row.id)) {
      for (let i = nested.length - 1; i >= 0; i--) stack.push({ row: nested[i], depth: depth + 1 })
    }
  }
  return result
}

export function photoUrl(value: string) {
  if (/^\/media\/products\/[a-f0-9-]{36}\/[a-f0-9-]{36}\/[a-f0-9]{32}\.webp$/.test(value)) return true
  if (!/^https?:\/\//i.test(value)) return false
  try { return new URL(value).href.length <= 2048 } catch { return false }
}

export const text = (max: number) => z.string().trim()
  .refine(value => !value.includes(String.fromCharCode(0)) && !/[\uD800-\uDFFF]/u.test(value), 'validation.invalidCharacter')
  .refine(value => Array.from(value).length <= max, msg('validation.max', { max }))
export const integer = (value: string, min = 0, max = 2147483647) =>
  /^[0-9]+$/.test(value) && BigInt(value) >= BigInt(min) && BigInt(value) <= BigInt(max)

// The API accepts UUIDs without restricting their version or variant.
const categoryId = z.guid()

export function schema(product: boolean) {
  return z.object({
    name: text(200).refine(Boolean, 'validation.enterAName'),
    description: text(2000),
    image_url: text(2048).refine(value => !value || photoUrl(value), 'validation.enterAURLStartingWithHttp').optional(),
    category: z.string().refine(value => (!product && !value) || categoryId.safeParse(value).success,
      'catalog.selectACategory'),
    sort_order: z.string().refine(value => integer(value), 'validation.enterAWholeNumberFrom0'),
    weight: z.string().refine(value => !value || integer(value, 1), 'validation.enterAWholeNumberFrom1'),
    price: z.string().refine(value => !product || integer(value, 0, 1000000), 'validation.enterWholeRupeesFrom0To'),
    is_active: z.boolean(),
    is_available: z.boolean(),
  })
}
export type Values = z.infer<ReturnType<typeof schema>>

export function initial(editor: Editor): Values {
  const item = editor.item
  const dish = editor.kind === 'products' ? editor.item : undefined
  return {
    name: item?.name ?? '', description: item?.description ?? '',
    sort_order: String(item?.sort_order ?? 0), is_active: item?.is_active ?? true,
    category: editor.kind === 'categories' ? editor.item?.parent_id ?? editor.parent ?? '' : dish?.category_id ?? '',
    ...(editor.kind === 'products' ? { image_url: dish?.image_url ?? '' } : {}),
    price: dish?.price.replace(/\.0+$/, '') ?? '', weight: String(dish?.weight ?? ''),
    is_available: dish?.is_available ?? true,
  }
}

function payload(values: Values, product: boolean): Record<string, unknown> {
  const common = {
    name: values.name, description: values.description || null,
    is_active: values.is_active, sort_order: Number(values.sort_order),
  }
  return product ? {
    ...common, image_url: values.image_url || null, category_id: values.category, price: BigInt(values.price).toString(),
    weight: values.weight ? Number(values.weight) : null, is_available: values.is_available,
  } : { ...common, parent_id: values.category || null }
}

export function request(editor: Editor, values: Values) {
  const product = editor.kind === 'products'
  const body = payload(values, product)
  const path = '/' + editor.kind
  if (!editor.item) return { method: 'post' as const, path, body }
  const before = payload(initial(editor), product)
  for (const key of Object.keys(body)) if (body[key] === before[key]) delete body[key]
  return { method: 'patch' as const, path: path + '/' + editor.item.id, body }
}

export function availability(id: string, available: boolean) {
  return { path: '/products/' + id, body: { is_available: available } }
}

export async function invalidate(client: QueryClient, categories: boolean) {
  if (categories) {
    // Products carry category IDs only. Reparenting can affect branch-filtered pages.
    await Promise.all([
      client.invalidateQueries({ queryKey: ['categories'] }),
      client.invalidateQueries({ queryKey: ['products', 'list'], predicate: query =>
        !!(query.queryKey[2] as { category_id?: string } | undefined)?.category_id }),
    ])
    return
  }
  await Promise.all(['products', 'analytics'].map(key => client.invalidateQueries({ queryKey: [key] })))
}
