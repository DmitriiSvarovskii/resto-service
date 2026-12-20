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
  const byGroup = new Map<string, Modifier[]>()
  for (const option of options.data ?? []) {
    const list = byGroup.get(option.modifier_group_id) ?? []
    list.push(option)
    byGroup.set(option.modifier_group_id, list)
  }
  return {
    groups: groups.data, byGroup, loading: groups.isPending || options.isPending,
    error: groups.error || options.error,
    retry: () => { groups.refetch(); options.refetch() },
  }
}

export function Summary({ group, options }: { group: Group; options: Modifier[] }) {
  const count = options.filter(item => item.is_active && item.is_available).length
  return <div className="group-summary">
    <b>{group.name}</b>
    <p>{limits(group.min_selections, group.max_selections)} · Вариантов: {options.length}</p>
    <p>Мин. {group.min_selections} · Макс. {group.max_selections} · {group.is_active ? 'Активна' : 'Неактивна'} · Порядок {group.sort_order}</p>
    {group.is_active && count < group.min_selections &&
      <p className="shortage">Доступно {count} из необходимых {group.min_selections}. Связанные блюда нельзя заказать.</p>}
  </div>
}
