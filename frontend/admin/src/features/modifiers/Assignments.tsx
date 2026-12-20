import { ApiError } from '@/api/http'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Plus, Unlink } from 'lucide-react'
import { Button } from '@/components/ui'
import { get, guardSession, write } from '@/features/auth/session'
import { exclusive } from '@/utils'
import { assignment, assignmentState, available, delta, move, refresh, type Group } from './model'
import { Summary, useGroups } from './shared'

export function Assignments({ id, draft, change, busy, pending }: {
  id: string; draft?: string[]; change: (ids?: string[]) => void
  busy: boolean; pending: (value: boolean) => void
}) {
  const client = useQueryClient()
  const catalog = useGroups()
  const assigned = useQuery({
    queryKey: ['assignments', id], staleTime: 0, networkMode: 'always',
    queryFn: ({ signal }) => get<Group[]>('/products/' + id + '/modifier-groups', signal),
  })
  const [guard] = useState(exclusive)
  const [baseline, remember] = useState<string>()
  const [choice, choose] = useState('')
  const [notice, notify] = useState<{ text: string; error?: boolean }>()
  const groups = catalog.groups ?? []
  const current = assigned.data?.map(group => group.id) ?? []
  const ids = draft ?? current
  const choices = available(groups, ids)

  function update(next: string[]) {
    notify(undefined)
    if (!draft) remember(current.join())
    change(next.join() === current.join() ? undefined : next)
  }
  function save() {
    return guard(async () => {
      pending(true)
      notify(undefined)
      try {
        const { path, body } = assignment(id, ids)
        const verify = guardSession()
        const latest = await assigned.refetch({ throwOnError: true })
        verify()
        const state = assignmentState(baseline, latest.data?.map(row => row.id), ids)
        if (state === 'current') {
          change(undefined)
          notify({ text: 'Текущие назначения уже совпадают с выбранными.' })
          return
        }
        if (state === 'conflict') {
          throw new ApiError(409, 'ASSIGNMENTS_CHANGED')
        }
        const result = await write<Group[]>('put', path, body)
        await client.cancelQueries({ queryKey: ['assignments', id] })
        verify()
        client.setQueriesData({ queryKey: ['assignments', id], exact: true }, result)
        change(undefined)
        await refresh(client, id)
        notify({ text: 'Назначения сохранены отдельно от полей блюда.' })
      } catch (error) {
        if (error instanceof ApiError && error.uncertain) void refresh(client, id)
        notify({ text: error instanceof ApiError ? error.message : 'Не удалось сохранить назначения.', error: true })
      } finally { pending(false) }
    })
  }
  const error = assigned.error || catalog.error
  return <section className="assignments">
    <h3>Модификаторы</h3>
    <p>Связи сохраняются отдельно. Отвязка не удаляет группу у других блюд.</p>
    {error && <button type="button" className="link" onClick={() => { catalog.retry(); assigned.refetch() }}>
      {error.message} Повторить
    </button>}
    {catalog.loading || !assigned.data ? <p>Загрузка…</p> :
      <fieldset disabled={busy}>
        {!ids.length && <p>Группы не назначены</p>}
        {ids.map((key, index) => {
          const group = groups.find(row => row.id === key) ?? assigned.data?.find(row => row.id === key)
          const options = catalog.byGroup.get(key) ?? []
          return <div key={key} className="assigned">
            <details>
              <summary>{group ? <Summary group={group} options={options} /> : 'Группа недоступна'}</summary>
              {!options.length && <p>Вариантов пока нет</p>}
              {options.map(option => <p key={option.id}>{option.name} · {delta(option.price_delta)}
                {!option.is_active && ' · Неактивно'}{!option.is_available && ' · В стоп-листе'}</p>)}
            </details>
            <div className="catalog-actions">
              <button className="icon" type="button" disabled={!index} aria-label="Выше"
                onClick={() => update(move(ids, index, -1))}><ArrowUp /></button>
              <button className="icon" type="button" disabled={index === ids.length - 1} aria-label="Ниже"
                onClick={() => update(move(ids, index, 1))}><ArrowDown /></button>
              <button className="icon" type="button" aria-label={'Отвязать · ' + group?.name} title="Отвязать"
                onClick={() => update(ids.filter(value => value !== key))}><Unlink /></button>
            </div>
          </div>
        })}
        {choices.length && ids.length < 256 ? <div className="link-controls">
          <select className="field" aria-label="Группа модификаторов" value={choice}
            onChange={event => choose(event.target.value)}>
            <option value="">Выберите группу</option>
            {choices.map(group => <option key={group.id} value={group.id}>
              {group.name}{!group.is_active && ' · Неактивна'}
            </option>)}
          </select>
          <Button type="button" className="outline-btn" disabled={!choices.some(row => row.id === choice)}
            onClick={() => { update([...ids, choice]); choose('') }}><Plus />Добавить группу</Button>
        </div> : <p>{ids.length >= 256 ? 'Назначено 256 групп' : groups.length ? 'Все группы назначены' : 'Создайте группу в разделе «Модификаторы»'}</p>}
      </fieldset>}
    {notice && <div role={notice.error ? 'alert' : 'status'} className={'notice ' + (notice.error ? 'danger' : 'success')}>{notice.text}</div>}
    {draft && <p>Сохраните назначения или сбросьте изменения перед сохранением блюда.</p>}
    {draft && <div className="link-controls">
      <Button type="button" disabled={busy || !!error || catalog.loading || !assigned.data}
        onClick={save}>{busy ? 'Сохранение…' : 'Сохранить назначения'}</Button>
      <button type="button" className="link" disabled={busy} onClick={() => {
        if (window.confirm('Отменить изменения назначений?')) { change(undefined); notify(undefined) }
      }}>Сбросить изменения</button>
    </div>}
  </section>
}
