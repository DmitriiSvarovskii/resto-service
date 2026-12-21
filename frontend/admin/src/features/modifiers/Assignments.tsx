import { tr, renderMessage } from '@/i18n'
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
          notify({ text: 'modifiers.theCurrentAssignmentsAlreadyMatchYour' })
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
        notify({ text: 'modifiers.assignmentsSavedSeparatelyFromDishDetails' })
      } catch (error) {
        if (error instanceof ApiError && error.uncertain) void refresh(client, id)
        notify({ text: error instanceof ApiError ? error.message : 'modifiers.couldNotSaveAssignments', error: true })
      } finally { pending(false) }
    })
  }
  const error = assigned.error || catalog.error
  return <section className="assignments">
    <h3>{tr('navigation.modifiers')}</h3>
    <p>{tr('modifiers.assignmentsAreSavedSeparatelyUnlinkingA')}</p>
    {error && <button type="button" className="link" onClick={() => { catalog.retry(); assigned.refetch() }}>
      {renderMessage(error.message)} {tr('navigation.retry')}
    </button>}
    {catalog.loading || !assigned.data ? <p>{tr('navigation.loading')}</p> :
      <fieldset disabled={busy}>
        {!ids.length && <p>{tr('modifiers.noGroupsAssigned')}</p>}
        {ids.map((key, index) => {
          const group = groups.find(row => row.id === key) ?? assigned.data?.find(row => row.id === key)
          const options = catalog.byGroup.get(key) ?? []
          return <div key={key} className="assigned">
            <details>
              <summary>{group ? <Summary group={group} options={options} /> : tr('modifiers.groupUnavailable')}</summary>
              {!options.length && <p>{tr('modifiers.noOptionsYet')}</p>}
              {options.map(option => <p key={option.id}>{option.name} · {delta(option.price_delta)}
                {!option.is_active && tr('modifiers.inactive')}{!option.is_available && tr('modifiers.soldOut')}</p>)}
            </details>
            <div className="catalog-actions">
              <button className="icon" type="button" disabled={!index} aria-label={tr('modifiers.moveUp')}
                onClick={() => update(move(ids, index, -1))}><ArrowUp /></button>
              <button className="icon" type="button" disabled={index === ids.length - 1} aria-label={tr('modifiers.moveDown')}
                onClick={() => update(move(ids, index, 1))}><ArrowDown /></button>
              <button className="icon" type="button" aria-label={tr('catalog.unlink', { value: group?.name ?? '' })} title={tr('catalog.unlinkLabel')}
                onClick={() => update(ids.filter(value => value !== key))}><Unlink /></button>
            </div>
          </div>
        })}
        {choices.length && ids.length < 256 ? <div className="link-controls">
          <select className="field" aria-label={tr('modifiers.modifierGroup')} value={choice}
            onChange={event => choose(event.target.value)}>
            <option value="">{tr('modifiers.selectAGroup')}</option>
            {choices.map(group => <option key={group.id} value={group.id}>
              {group.name}{!group.is_active && tr('modifiers.inactiveLabel')}
            </option>)}
          </select>
          <Button type="button" className="outline-btn" disabled={!choices.some(row => row.id === choice)}
            onClick={() => { update([...ids, choice]); choose('') }}><Plus />{tr('modifiers.addGroup')}</Button>
        </div> : <p>{ids.length >= 256 ? tr('modifiers.256GroupsAssigned') : groups.length ? tr('modifiers.allGroupsAssigned') : tr('modifiers.createAGroupInModifiers')}</p>}
      </fieldset>}
    {notice && <div role={notice.error ? 'alert' : 'status'} className={'notice ' + (notice.error ? 'danger' : 'success')}>{renderMessage(notice.text)}</div>}
    {draft && <p>{tr('modifiers.saveOrResetAssignmentsBeforeSaving')}</p>}
    {draft && <div className="link-controls">
      <Button type="button" disabled={busy || !!error || catalog.loading || !assigned.data}
        onClick={save}>{busy ? tr('catalog.saving') : tr('modifiers.saveAssignments')}</Button>
      <button type="button" className="link" disabled={busy} onClick={() => {
        if (window.confirm(tr('modifiers.discardAssignmentChanges'))) { change(undefined); notify(undefined) }
      }}>{tr('modifiers.resetChanges')}</button>
    </div>}
  </section>
}
