import { zodResolver } from '@hookform/resolvers/zod'
import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/http'
import { exclusive } from '@/utils'
import {
  assignment, assignmentState, availability, available, delta, initial, limits, move, refresh, request, schema,
  type Group, type Modifier,
} from './model'

const group: Group = {
  id: 'g1', name: 'Размер', description: null, min_selections: 1, max_selections: 1,
  sort_order: 0, is_active: true,
}
const option: Modifier = {
  id: 'm1', modifier_group_id: group.id, name: '30 см', price_delta: '90',
  sort_order: 1, is_active: true, is_available: true,
}
const editor = { kind: 'modifiers', group, item: option } as const
const values = initial(editor)

describe('modifier rules', () => {
  it('maps the group limit error and invalid surcharge to their own fields', async () => {
    const result = await zodResolver(schema)(
      { ...values, min_selections: '2', max_selections: '1', price_delta: '0.5' },
      undefined, { fields: {}, shouldUseNativeValidation: false },
    )
    expect(result.values).toEqual({})
    expect(result.errors).toMatchObject({
      max_selections: { message: 'Максимум не может быть меньше минимума' },
      price_delta: { message: 'От 0 до 1 000 000 ₽, целые рубли' },
    })
  })

  it.each([['-1', '1'], ['1', '0'], ['1.5', '2'], ['0', '2.1'], ['0', '2147483648']])(
    'rejects invalid limits %s to %s', (min, max) => {
      expect(schema.safeParse({ ...values, min_selections: min, max_selections: max }).success).toBe(false)
    })
  it('derives required selection from the minimum', () => {
    expect(limits(0, 2)).toContain('Необязательная')
    expect(limits(1, 1)).toContain('ровно 1')
    expect(limits(1, 3)).toContain('от 1 до 3')
    expect(schema.safeParse({ ...values, min_selections: '0', max_selections: '0' }).success).toBe(true)
  })
  it.each(['-1', '0.5', '20,25', '1e3', '1000001', ''])('rejects price %s', price_delta => {
    expect(schema.safeParse({ ...values, price_delta }).success).toBe(false)
  })
  it('formats zero and whole surcharges', () => {
    expect(delta('0')).toBe('0 ₽')
    expect(delta('150')).toBe('+150 ₽')
    expect(schema.safeParse({ ...values, price_delta: '1000000' }).success).toBe(true)
  })
  it('creates and edits groups without sending unrelated fields', () => {
    const form = { kind: 'groups', item: group } as const
    expect(request({ kind: 'groups' }, initial(form))).toEqual({
      method: 'post', path: '/modifier-groups',
      body: { name: 'Размер', description: null, min_selections: 1, max_selections: 1, sort_order: 0, is_active: true },
    })
    expect(request(form, { ...initial(form), is_active: false })).toEqual({
      method: 'patch', path: '/modifier-groups/g1', body: { is_active: false },
    })
  })
  it('sets the parent only during creation and separates availability from activity', () => {
    expect(request({ kind: 'modifiers', group }, values)).toEqual({
      method: 'post', path: '/modifiers',
      body: { name: '30 см', sort_order: 1, modifier_group_id: 'g1', price_delta: '90', is_available: true, is_active: true },
    })
    expect(request(editor, { ...values, price_delta: '150', is_active: false })).toEqual({
      method: 'patch', path: '/modifiers/m1', body: { price_delta: '150', is_active: false },
    })
    expect(availability('m1', false)).toEqual({ path: '/modifiers/m1', body: { is_available: false } })
  })
})

describe('shared assignments', () => {
  it('excludes assigned groups, rejects repeats and enforces the array limit', () => {
    expect(available([group], ['g1'])).toEqual([])
    expect(() => assignment('a', ['g1', 'g1'])).toThrow()
    expect(() => assignment('a', Array.from({ length: 257 }, (_, i) => String(i)))).toThrow()
  })
  it('reorders and detaches without mutating other dishes', () => {
    const ids = ['g1', 'g2']
    const other = assignment('b', ids)
    expect(assignment('a', move(ids, 1, -1)).body.modifier_group_ids).toEqual(['g2', 'g1'])
    expect(assignment('a', [])).toEqual({ path: '/products/a/modifier-groups', body: { modifier_group_ids: [] } })
    expect(other.body.modifier_group_ids).toEqual(['g1', 'g2'])
  })
  it('blocks duplicate submissions and propagates errors without retries', async () => {
    const guard = exclusive()
    const save = vi.fn(async () => { throw new ApiError(422, 'INVALID_SELECTION_LIMITS') })
    const pending = guard(save)
    await guard(save)
    await expect(pending).rejects.toThrow('Минимум')
    expect(save).toHaveBeenCalledTimes(1)
    await expect(guard(save)).rejects.toThrow('Минимум')
    expect(save).toHaveBeenCalledTimes(2)
  })
  it('invalidates all assignments for shared changes and only one for local edits', async () => {
    const client = new QueryClient()
    const keys = [['modifier-groups'], ['modifiers'], ['assignments', 'a'], ['assignments', 'b'], ['products'], ['orders']]
    for (const key of keys) client.setQueryData(key, [])
    const flags = () => keys.map(key => client.getQueryState(key)?.isInvalidated)
    await refresh(client, 'a')
    expect(flags()).toEqual([false, false, true, false, true, false])
    await refresh(client)
    expect(flags()).toEqual([true, true, true, true, true, false])
    client.clear()
  })
})

it('checks assignment order and avoids replaying an already applied PUT', () => {
  expect(assignmentState('a,b', ['a', 'b'], ['b', 'a'])).toBe('save')
  expect(assignmentState('a,b', ['b', 'a'], ['b', 'a'])).toBe('current')
  expect(assignmentState('a,b', ['b', 'a'], [])).toBe('conflict')
  expect(assignmentState('a', [], [])).toBe('current')
  expect(assignmentState('', undefined, ['a'])).toBe('conflict')
})
