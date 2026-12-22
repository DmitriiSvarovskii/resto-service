import { Coverage } from '@/features/content/Translations'
import { tr, num } from '@/i18n'
import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { get } from '@/features/auth/session'
import { limits, type Group, type Modifier } from './model'
import './modifiers.css'

export function useGroups() {
  const groups = useQuery({
    queryKey: ['modifier-groups'], staleTime: 0,
    queryFn: ({ signal }) => get<Group[]>('/modifier-groups', signal),
  })
  const options = useQuery({
    queryKey: ['modifiers'], staleTime: 0,
    queryFn: ({ signal }) => get<Modifier[]>('/modifiers', signal),
  })
  const byGroup = useMemo(() => {
    const result = new Map<string, Modifier[]>()
    for (const option of options.data ?? []) {
      const list = result.get(option.modifier_group_id) ?? []
      list.push(option)
      result.set(option.modifier_group_id, list)
    }
    return result
  }, [options.data])
  return {
    groups: groups.data, byGroup, loading: groups.isPending || options.isPending,
    error: groups.error || options.error,
    retry: () => { groups.refetch(); options.refetch() },
  }
}

export function Summary({ group, options }: { group: Group; options: Modifier[] }) {
  const count = options.filter(item => item.is_active && item.is_available).length
  return <div className="group-summary">
    <b>{group.name}</b><Coverage item={group} />
    <p>{limits(group.min_selections, group.max_selections)} {tr('modifiers.optionsLabel')} {num(options.length)}</p>
    <p>{tr('modifiers.min')} {num(group.min_selections)} {tr('modifiers.max')} {num(group.max_selections)} · {group.is_active ? tr('catalog.active') : tr('catalog.inactive')} {tr('modifiers.sortOrder')} {num(group.sort_order)}</p>
    {group.is_active && count < group.min_selections &&
      <p className="shortage">{tr('modifiers.shortage', { available: num(count), needed: num(group.min_selections) })}</p>}
  </div>
}
