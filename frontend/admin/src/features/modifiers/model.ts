import type { Translations } from '@/features/content/model'
import { tr, num } from '@/i18n'
import type { QueryClient } from '@tanstack/react-query'
import { z } from 'zod'
import { integer, text } from '@/features/catalog/model'
import { rupees } from '@/utils'

interface Entry {
  id: string
  translations?: Translations
  name: string
  is_active: boolean
  sort_order: number
}
export interface Group extends Entry {
  description: string | null
  min_selections: number
  max_selections: number
}
export interface Modifier extends Entry {
  modifier_group_id: string
  price_delta: string
  is_available: boolean
}
export type Editor = { kind: 'groups'; item?: Group } | { kind: 'modifiers'; group: Group; item?: Modifier }

export function limits(min: number, max: number) {
  if (!max) return tr('modifiers.optionalSelectionDisabled')
  if (!min) return tr('modifiers.upTo', { max: num(max) })
  return min === max ? tr('modifiers.exact', { min: num(min) }) : tr('modifiers.range', { min: num(min), max: num(max) })
}

export function delta(price: string) {
  return (/^0+(?:\.0+)?$/.test(price) ? '' : '+') + rupees(price)
}

const count = z.string().refine(value => integer(value), 'validation.enterAWholeNumberFrom0')
export const schema = z.object({
  name: text(200).refine(Boolean, 'validation.enterAName'),
  description: text(2000),
  sort_order: count,
  min_selections: count,
  max_selections: count,
  price_delta: z.string().refine(value => integer(value, 0, 1000000), 'validation.enterWholeRupeesFrom0To'),
  is_active: z.boolean(),
  is_available: z.boolean(),
}).refine(value => !(Number(value.min_selections) > Number(value.max_selections)), {
  path: ['max_selections'], message: 'modifiers.maximumCannotBeLessThanMinimum',
})
export type Values = z.infer<typeof schema>

export function initial(editor: Editor): Values {
  const group = editor.kind === 'groups' ? editor.item : undefined
  const option = editor.kind === 'modifiers' ? editor.item : undefined
  return {
    name: editor.item?.name ?? '', description: group?.description ?? '',
    sort_order: String(editor.item?.sort_order ?? 0), is_active: editor.item?.is_active ?? true,
    min_selections: String(group?.min_selections ?? 0), max_selections: String(group?.max_selections ?? 1),
    price_delta: option?.price_delta.replace(/\.0+$/, '') ?? '0', is_available: option?.is_available ?? true,
  }
}

function payload(editor: Editor, values: Values): Record<string, unknown> {
  const entry = { name: values.name, sort_order: Number(values.sort_order), is_active: values.is_active }
  if (editor.kind === 'groups') return {
    ...entry, description: values.description || null,
    min_selections: Number(values.min_selections), max_selections: Number(values.max_selections),
  }
  return {
    ...entry, price_delta: BigInt(values.price_delta).toString(), is_available: values.is_available,
    ...(!editor.item && { modifier_group_id: editor.group.id }),
  }
}

export function request(editor: Editor, values: Values) {
  const path = editor.kind === 'groups' ? '/modifier-groups' : '/modifiers'
  const body = payload(editor, values)
  if (!editor.item) return { method: 'post' as const, path, body }
  const before = payload(editor, initial(editor))
  for (const key of Object.keys(body)) if (body[key] === before[key]) delete body[key]
  return { method: 'patch' as const, path: path + '/' + editor.item.id, body }
}

export function availability(id: string, value: boolean) {
  return { path: '/modifiers/' + id, body: { is_available: value } }
}

export function assignmentState(baseline: string | undefined, latest: string[] | undefined, draft: string[]) {
  if (!latest || baseline === undefined) return 'conflict'
  if (latest.join() === draft.join()) return 'current'
  return latest.join() === baseline ? 'save' : 'conflict'
}

export function assignment(id: string, ids: string[]) {
  if (new Set(ids).size !== ids.length || ids.length > 256) throw new Error('modifiers.selectUpTo256DistinctGroups')
  return { path: '/products/' + id + '/modifier-groups', body: { modifier_group_ids: ids } }
}

export function available(groups: Group[], ids: string[]) {
  return groups.filter(group => !ids.includes(group.id))
}

export function move(ids: string[], index: number, offset: number) {
  const result = [...ids]
  const [id] = result.splice(index, 1)
  result.splice(index + offset, 0, id)
  return result
}

export function refresh(client: QueryClient, productId?: string) {
  const keys = productId ? [['assignments', productId]] :
    [['modifier-groups'], ['modifiers'], ['assignments'], ['analytics', 'live']]
  // Unknown outcomes may affect editor data. Defer the product read to its next observer.
  return Promise.all([
    client.invalidateQueries({ queryKey: ['products'], refetchType: 'none' }),
    ...keys.map(queryKey => client.invalidateQueries({ queryKey })),
  ])
}
