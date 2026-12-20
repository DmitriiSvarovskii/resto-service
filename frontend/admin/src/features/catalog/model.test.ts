import { zodResolver } from '@hookform/resolvers/zod'
import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/http'
import { exclusive } from '@/utils'
import { availability, initial, invalidate, photoUrl, request, schema, tree, type Category, type Product } from './model'

const base = { name: 'Суп', image_url: null, description: null, is_active: true, sort_order: 0 }
const category = '00000000-0000-4000-8000-000000000001'
const dish: Product = {
  ...base, id: 'dish', price: '270', category_id: category, weight: 300, is_available: true,
}
const editor = { kind: 'products', item: dish } as const
const values = initial(editor)

describe('category tree', () => {
  const rows: Category[] = Array.from({ length: 5000 }, (_, i) => ({
    ...base, id: String(i), parent_id: i ? String(i - 1) : null,
  }))
  it('handles deep branches without recursion and preserves sibling order', () => {
    const flat = tree([...rows, { ...rows[0], id: 'last' }])
    expect(flat[4999].depth).toBe(4999)
    expect(flat[5000].row.id).toBe('last')
    expect(tree(rows, new Set(['1'])).map(item => item.row.id)).toEqual(['0', '1'])
  })
  it('removes the edited node and all its descendants from parent choices', () => {
    expect(tree(rows, undefined, '2').map(item => item.row.id)).toEqual(['0', '1'])
    expect(tree(rows, undefined, '0')).toEqual([])
  })
  it('creates a root and clears the parent when moving to the root', () => {
    const root = { kind: 'categories' } as const
    const input = schema(false).parse({ ...initial(root), name: '  Супы ' })
    expect(request(root, input)).toMatchObject({
      method: 'post', path: '/categories', body: { name: 'Супы', parent_id: null },
    })
    expect(request({ kind: 'categories', item: { ...base, name: 'Супы', id: 'child', parent_id: category } }, input))
      .toEqual({ method: 'patch', path: '/categories/child', body: { parent_id: null } })
  })
})

describe('dish form', () => {
  it('keeps canonical GUIDs without imposing a UUID version or variant', () => {
    for (const id of [category, 'ABCDEF12-3456-4ABC-0123-456789ABCDEF', 'abcdef12-3456-9abc-8123-456789abcdef']) {
      const dishInput = schema(true).parse({ ...values, category: id })
      expect(dishInput.category).toBe(id)
      const parent = schema(false).parse({ ...values, category: id })
      expect(request({ kind: 'categories' }, parent).body.parent_id).toBe(id)
    }
  })

  it('rejects malformed identifiers and requires a category only for dishes', () => {
    for (const id of [category.slice(1), category.replaceAll('-', ''), 'g' + category.slice(1), category + ' ']) {
      for (const product of [true, false]) {
        expect(schema(product).safeParse({ ...values, category: id }).success).toBe(false)
      }
    }
    expect(schema(false).parse({ ...values, category: '' }).category).toBe('')
    expect(schema(true).safeParse({ ...values, category: '' }).success).toBe(false)
  })

  it('returns field errors through the resolver and sends only changed values after correction', async () => {
    const resolve = zodResolver(schema(true))
    const options = { fields: {}, shouldUseNativeValidation: false }
    const invalid = await resolve({ ...values, category: '', price: '1.50' }, undefined, options)
    expect(invalid.values).toEqual({})
    expect(invalid.errors).toMatchObject({
      category: { message: 'Выберите категорию' },
      price: { message: 'От 0 до 1 000 000 ₽, целые рубли' },
    })
    const corrected = { ...values, name: '  Суп  ', price: '000301' }
    const valid = await resolve(corrected, undefined, options)
    expect(valid.errors).toEqual({})
    expect(valid.values).toEqual({ ...values, price: '000301' })
    expect(request(editor, schema(true).parse(valid.values))).toEqual({
      method: 'patch', path: '/products/dish', body: { price: '301' },
    })
  })

  it.each(['', '-1', '1.00', '0.5', '12,2', '1e3', '1000001'])('rejects invalid price %s', price => {
    expect(schema(true).safeParse({ ...values, price }).success).toBe(false)
  })
  it.each(['0', '1000000'])('keeps %s as exact whole rubles', price => {
    const input = schema(true).parse({ ...values, price })
    expect(request({ kind: 'products' }, input)).toMatchObject({
      method: 'post', path: '/products', body: { price, category_id: category, weight: 300 },
    })
  })
  it('checks text, category, image and numeric limits', () => {
    for (const changes of [{ name: '  ' }, { name: 'a'.repeat(201) }, { description: 'a'.repeat(2001) },
      { category: '' }, { weight: '0' }, { sort_order: '2147483648' }, { image_url: 'file:///photo' }]) {
      expect(schema(true).safeParse({ ...values, ...changes }).success).toBe(false)
    }
    expect(photoUrl('https://example.org/photo.jpg')).toBe(true)
  })
  it('only patches changed fields, including explicit nulls', () => {
    const item = { ...dish, image_url: 'https://example.org/a.jpg' }
    expect(request({ ...editor, item }, { ...values, weight: '', is_active: false })).toEqual({
      path: '/products/dish', method: 'patch', body: { image_url: null, weight: null, is_active: false },
    })
    expect(availability('dish', false)).toEqual({ path: '/products/dish', body: { is_available: false } })
  })
  it('blocks duplicate attempts and releases the guard on failure', async () => {
    const guard = exclusive()
    const save = vi.fn(async () => { throw new ApiError(409, 'CATEGORY_CYCLE') })
    const pending = guard(save)
    await guard(save)
    await expect(pending).rejects.toThrow('цикл')
    expect(save).toHaveBeenCalledTimes(1)
    await expect(guard(save)).rejects.toThrow('цикл')
    expect(save).toHaveBeenCalledTimes(2)
  })
  it('refreshes all product filter variants and related categories only as needed', async () => {
    const client = new QueryClient()
    const keys = [['products', 'list', 'active'], ['products', 'list', 'all'], ['categories'], ['orders']]
    for (const key of keys) client.setQueryData(key, true)
    const flags = () => keys.map(key => client.getQueryState(key)?.isInvalidated)
    await invalidate(client, false)
    expect(flags()).toEqual([true, true, false, false])
    await invalidate(client, true)
    expect(flags()).toEqual([true, true, true, false])
    client.clear()
  })
})
