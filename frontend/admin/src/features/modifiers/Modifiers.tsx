import '@/features/catalog/catalog.css'
import { ApiError } from '@/api/http'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, Pencil, Plus } from 'lucide-react'
import { Button, Switch } from '@/components/ui'
import { State } from '@/components/State'
import { patch } from '@/features/auth/session'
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
      if (shortage && !window.confirm('Доступных вариантов станет меньше минимума. Связанные блюда нельзя будет заказать. Продолжить?')) return
      setBusy(true)
      notify(undefined)
      try {
        const { path, body } = availability(option.id, !option.is_available)
        const updated = await patch<Modifier>(path, body, option)
        client.setQueriesData<Modifier[]>({ queryKey: ['modifiers'], exact: true },
          current => current?.map(row => row.id === updated.id ? updated : row))
        notify({ text: updated.name + (updated.is_available ? ' · Доступно для заказа' : ' · В стоп-листе') })
        await refresh(client)
      } catch (err) {
        if (err instanceof ApiError && (err.uncertain || err.status === 409 || err.status === 404)) {
          void refresh(client)
        }
        notify({ text: err instanceof ApiError ? err.message : 'Не удалось обновить доступность.', error: true })
      } finally { setBusy(false) }
    })
  }

  return <section className="catalog panel">
    <div className="panel-head"><h2>Группы выбора</h2>
      <Button disabled={busy} onClick={() => edit({ kind: 'groups' })}><Plus />Добавить группу</Button></div>
    {notice && <div className={'notice ' + (notice.error ? 'danger' : 'success')}
      role={notice.error ? 'alert' : 'status'}>{notice.text}</div>}
    {error || loading || !groups ? <State error={error} retry={retry} /> :
      !groups.length ? <State text="Групп пока нет" /> : groups.map(group => {
        const options = byGroup.get(group.id) ?? []
        const count = options.filter(item => item.is_active && item.is_available).length
        const open = expanded.includes(group.id)
        return <article className="modifier-block" key={group.id}>
          <div className="modifier-heading">
            <button className="icon" aria-expanded={open} aria-label={'Варианты · ' + group.name}
              onClick={() => setExpanded(open ? expanded.filter(id => id !== group.id) : [...expanded, group.id])}>
              {open ? <ChevronDown /> : <ChevronRight />}</button>
            <Summary group={group} options={options} />
            <button className="icon" disabled={busy} aria-label={'Изменить группу · ' + group.name}
              onClick={() => edit({ kind: 'groups', item: group })}><Pencil /></button>
          </div>
          {open && <div className="modifier-items">
            {group.description && <p>{group.description}</p>}
            <p>Изменения и стоп-лист действуют для всех блюд с этой группой.</p>
            {options.map(item => <div key={item.id} className="modifier-row">
              <div><b>{item.name}</b><p>{item.is_active ? 'Активно' : 'Неактивно'} · Порядок {item.sort_order}</p></div>
              <b>{delta(item.price_delta)}</b>
              <div className="catalog-actions">
                Доступно для заказа
                <Switch checked={item.is_available} disabled={busy} aria-label={'Доступно для заказа · ' + item.name}
                  onCheckedChange={() => toggle(item, group.is_active && item.is_active && item.is_available && count <= group.min_selections)} />
                <button className="icon" disabled={busy} aria-label={'Изменить · ' + item.name}
                  onClick={() => edit({ kind: 'modifiers', group, item })}><Pencil /></button>
              </div>
            </div>)}
            <Button className="outline-btn" disabled={busy} onClick={() => edit({ kind: 'modifiers', group })}>
              <Plus />Добавить модификатор
            </Button>
          </div>}
        </article>
      })}
    {editor && <ModifierEditor editor={editor} close={() => edit(undefined)} saved={() => {
      notify({ text: editor.kind === 'groups' ? 'Группа сохранена' : 'Модификатор сохранён' })
      edit(undefined)
    }} />}
  </section>
}
