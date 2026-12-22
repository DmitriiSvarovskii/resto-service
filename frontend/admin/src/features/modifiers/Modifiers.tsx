import { Coverage } from '@/features/content/Translations'
import { tr, msg, renderMessage, num } from '@/i18n'
import '@/features/catalog/catalog.css'
import { ApiError } from '@/api/http'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, Pencil, Plus } from 'lucide-react'
import { Button, Switch } from '@/components/ui'
import { State } from '@/components/State'
import { guardSession, patch } from '@/features/auth/session'
import { exclusive } from '@/utils'
import { ModifierEditor } from './Editor'
import { Summary, useGroups } from './shared'
import { availability, delta, refresh, type Editor, type Modifier } from './model'

export function Modifiers() {
  const { groups, byGroup, error, loading, retry } = useGroups()
  const [expanded, setExpanded] = useState<string[]>([])
  const [editor, edit] = useState<Editor>()
  const [busy, setBusy] = useState(false)
  const [guard] = useState(exclusive)
  const [notice, notify] = useState<{ text: string; error?: boolean }>()
  const client = useQueryClient()

  function toggle(option: Modifier, shortage: boolean) {
    return guard(async () => {
      if (shortage && !window.confirm(tr('modifiers.thereWillBeFewerOptionsThan'))) return
      setBusy(true)
      notify(undefined)
      try {
        const { path, body } = availability(option.id, !option.is_available)
        const verify = guardSession()
        const updated = await patch<Modifier>(path, body, option)
        await client.cancelQueries({ queryKey: ['modifiers'], exact: true })
        verify()
        client.setQueriesData<Modifier[]>({ queryKey: ['modifiers'], exact: true },
          current => current?.map(row => row.id === updated.id ? updated : row))
        notify({ text: msg(updated.is_available ? 'catalog.available' : 'catalog.stopped', { name: updated.name }) })
        void client.invalidateQueries({ queryKey: ['analytics', 'live'] })
      } catch (err) {
        if (err instanceof ApiError && (err.uncertain || err.status === 409 || err.status === 404)) {
          void refresh(client)
        }
        notify({ text: err instanceof ApiError ? err.message : 'modifiers.couldNotUpdateAvailability', error: true })
      } finally { setBusy(false) }
    })
  }

  return <section className="catalog panel">
    <div className="panel-head"><h2>{tr('modifiers.optionGroups')}</h2>
      <Button disabled={busy} onClick={() => edit({ kind: 'groups' })}><Plus />{tr('modifiers.addGroup')}</Button></div>
    {notice && <div className={'notice ' + (notice.error ? 'danger' : 'success')}
      role={notice.error ? 'alert' : 'status'}>{renderMessage(notice.text)}</div>}
    {error || loading || !groups ? <State error={error} retry={retry} /> :
      !groups.length ? <State text={tr('modifiers.noGroupsYet')} /> : groups.map(group => {
        const options = byGroup.get(group.id) ?? []
        const count = options.filter(item => item.is_active && item.is_available).length
        const open = expanded.includes(group.id)
        return <article className="modifier-block" key={group.id}>
          <div className="modifier-heading">
            <button className="icon" aria-expanded={open} aria-label={tr('modifiers.options', { value: group.name })}
              onClick={() => setExpanded(open ? expanded.filter(id => id !== group.id) : [...expanded, group.id])}>
              {open ? <ChevronDown /> : <ChevronRight />}</button>
            <Summary group={group} options={options} />
            <button className="icon" disabled={busy} aria-label={tr('modifiers.editGroupLabel', { value: group.name })}
              onClick={() => edit({ kind: 'groups', item: group })}><Pencil /></button>
          </div>
          {open && <div className="modifier-items">
            {group.description && <p>{group.description}</p>}
            <p>{tr('modifiers.changesAndSoldOutSettingsApply')}</p>
            {options.map(item => <div key={item.id} className="modifier-row">
              <div><b>{item.name}</b><Coverage item={item} /><p>{item.is_active ? tr('catalog.activeDish') : tr('catalog.inactiveLabel')} {tr('modifiers.sortOrder')} {num(item.sort_order)}</p></div>
              <b>{delta(item.price_delta)}</b>
              <div className="catalog-actions">
                {tr('catalog.availableToOrder')}
                <Switch checked={item.is_available} disabled={busy} aria-label={tr('catalog.availableToOrderLabel', { value: item.name })}
                  onCheckedChange={() => toggle(item, group.is_active && item.is_active && item.is_available && count <= group.min_selections)} />
                <button className="icon" disabled={busy} aria-label={tr('catalog.editLabel', { value: item.name })}
                  onClick={() => edit({ kind: 'modifiers', group, item })}><Pencil /></button>
              </div>
            </div>)}
            <Button className="outline-btn" disabled={busy} onClick={() => edit({ kind: 'modifiers', group })}>
              <Plus />{tr('modifiers.addModifier')}
            </Button>
          </div>}
        </article>
      })}
    {editor && <ModifierEditor editor={editor} close={() => edit(undefined)} saved={() => {
      notify({ text: editor.kind === 'groups' ? 'modifiers.groupSaved' : 'modifiers.modifierSaved' })
      edit(undefined)
    }} />}
  </section>
}
