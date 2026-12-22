import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/http'
import { State } from '@/components/State'
import { Button, Input, Modal, Switch } from '@/components/ui'
import { broadcastAction, get, write } from '@/features/auth/session'
import { discard, useDraft } from '@/hooks/useDraft'
import { locale, num, renderMessage, tr, type Key } from '@/i18n'

type Result = { at: string; state: string }
type Campaign = {
  id: string; revision: number; name: string; body: string; groups: string[]; active: boolean
  menu_button: boolean; weekdays: number[]; send_time: string; photo: boolean; next?: string; last?: Result
}
type Overview = { menu_label: string; menu_url: string | null; timezone: string; enabled: boolean; groups: Record<string, string>; items: Campaign[] }
type Entry = Result & {
  id: string; name: string; recipient: string; chat: string; manual: boolean; failure?: string; attempts: number
}
const path = '/broadcasts'
const week = [0, 1, 2, 3, 4, 5, 6]
const weekday = (day: number) => new Intl.DateTimeFormat(locale(), {
  weekday: 'short', timeZone: 'UTC',
}).format(new Date(Date.UTC(2024, 0, 1 + day)))
const result = (value: string) => renderMessage('broadcast.' + (value === 'photo' ? 'photoError' : value))
const image = (item: Campaign) => item.photo ? '/api/v1/admin/broadcasts/' + item.id + '/photo?v=' + item.revision : ''
function toggle<T>(items: T[], item: T) {
  return items.includes(item) ? items.filter(value => value !== item) : [...items, item]
}

export function Broadcasts() {
  const cache = useQueryClient()
  const [page, setPage] = useState(0)
  const [draft, setDraft] = useState<Campaign>()
  const [file, setFile] = useState<File>()
  const [url, setUrl] = useState('')
  const [preview, setPreview] = useState<Campaign>()
  const [notice, setNotice] = useState<{ text: string; error?: boolean }>()
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const pending = useRef(new Map<string, string>())
  const query = useQuery({ queryKey: [path], queryFn: ({ signal }) => get<Overview>(path, signal),
    refetchOnMount: 'always', refetchOnWindowFocus: 'always', refetchIntervalInBackground: false,
    refetchInterval: q => q.state.data?.items.some(item =>
      ['pending', 'sending', 'retry'].includes(item.last?.state ?? '')) ? 15000 : 60000 })
  const history = useQuery({ queryKey: [path, 'history', page],
    queryFn: ({ signal }) => get<Entry[]>(path + '/history', signal, { page }),
    refetchOnWindowFocus: 'always', refetchIntervalInBackground: false,
    refetchInterval: q => q.state.data?.some(row => ['pending', 'sending', 'retry'].includes(row.state)) ? 15000 : 60000 })
  useDraft(!!draft, busy)
  useEffect(() => {
    if (!file) { setUrl(''); return }
    const object = URL.createObjectURL(file)
    setUrl(object)
    return () => URL.revokeObjectURL(object)
  }, [file])
  if (!query.data) return <State error={query.error} retry={() => query.refetch()} />
  const { timezone, groups, enabled, items, menu_url } = query.data
  const date = (value?: string) => value ? new Intl.DateTimeFormat(locale(), {
    timeZone: timezone, dateStyle: 'medium', timeStyle: 'short',
  }).format(new Date(value)) : '—'
  const names = (item: Campaign) => item.groups.map(id => groups[id] ?? id).join(', ')
  const photo = draft && (file ? url : image(draft))
  const limit = file || draft?.photo ? 1024 : 4096
  function edit(item?: Campaign) {
    setFile(undefined)
    setNotice(undefined)
    setDraft(item)
  }
  async function run(task: () => Promise<void>, success: Key) {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setNotice(undefined)
    try {
      await task()
      edit()
      setPage(0)
      setNotice({ text: success })
      await cache.invalidateQueries({ queryKey: [path] })
    } catch (error) {
      setNotice({ text: error instanceof ApiError ? error.message : 'errors.unknown', error: true })
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  function save(item: Campaign) {
    const { name, body, groups: ids, weekdays, active, send_time, revision } = item
    if (item.menu_button && !menu_url) {
      setNotice({ error: true, text: 'errors.BOT_MENU_REQUIRED' })
      return
    }
    if (!name.trim() || !body.trim() || !send_time || !weekdays.length || !ids.length
        || (ids.some(id => !groups[id]) && (active || !revision || !!draft))
        || [...body].length > (file || item.photo ? 1024 : 4096)) {
      setNotice({ error: true, text: 'broadcast.invalid' })
      return
    }
    void run(() => write<void>('put', path + '/' + item.id, {
      name, body, groups: ids, weekdays, active, send_time, revision,
      menu_button: item.menu_button,
      remove_photo: !item.photo && !file,
    }, undefined, file), 'broadcast.saved')
  }
  function send(item: Campaign) {
    if (!window.confirm(tr('broadcast.question', { name: item.name, groups: names(item) }))) return
    const key = item.id + ':' + item.revision
    const id = pending.current.get(key) ?? crypto.randomUUID()
    pending.current.set(key, id)
    void run(async () => {
      await broadcastAction(item.id, item.revision, id)
      pending.current.delete(key)
    }, 'broadcast.queued')
  }
  const message = notice && <div role={notice.error ? 'alert' : 'status'}
    className={notice.error ? 'notice danger' : 'notice'}>{renderMessage(notice.text)}</div>
  return <div className="broadcasts">
    <section className="panel">
      <div className="panel-head"><h2>{tr('broadcast.title')} · {timezone}</h2>
        {!draft && <Button disabled={busy} onClick={() => edit({
          id: crypto.randomUUID(), revision: 0, name: '', body: '', photo: false, menu_button: false,
          groups: [], weekdays: week, send_time: '', active: false,
        })}>{tr('broadcast.create')}</Button>}
      </div>
      {!enabled && <p className="notice">{tr('broadcast.off')}</p>}
      {query.error && <State error={query.error} retry={() => query.refetch()} />}
      {draft ? <form onSubmit={e => { e.preventDefault(); save(draft) }}>
        <fieldset disabled={busy} className="details">
          <label>{tr('broadcast.name')}<Input required value={draft.name} maxLength={100}
            onChange={e => setDraft({ ...draft, name: e.target.value })} /></label>
          <label>{tr('broadcast.body')} · {num([...draft.body].length)} / {num(limit)}
            <textarea className="field" required rows={5} value={draft.body}
              onChange={e => setDraft({ ...draft, body: e.target.value })} />
          </label>
          <div className="bot-actions">
            {photo && <img className="broadcast-thumb" src={photo} alt={tr('broadcast.photo')} />}
            <label>{tr(photo ? 'broadcast.replace' : 'broadcast.photo')}
              <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
                const selected = e.target.files?.[0]
                e.target.value = ''
                if (!selected) return
                if (selected.size > 20 * 1024 ** 2) {
                  setNotice({ error: true, text: 'errors.PHOTO_SIZE' })
                  return
                }
                setNotice(undefined)
                setFile(selected)
              }} />
            </label>
            {photo && <Button type="button" className="outline-btn" onClick={() => {
              setFile(undefined)
              setDraft({ ...draft, photo: false })
            }}>{tr('broadcast.clear')}</Button>}
          </div>
          <div role="group" aria-label={tr('broadcast.groups')}>
            <b>{tr('broadcast.groups')}</b>
            {!Object.keys(groups).length && <p>{tr('broadcast.noGroups')}</p>}
            <div className="bot-actions">{[...new Set([...Object.keys(groups), ...draft.groups])].map(id =>
              <label key={id}><input type="checkbox" checked={draft.groups.includes(id)}
                onChange={() => setDraft({ ...draft, groups: toggle(draft.groups, id) })} />
                {groups[id] ?? tr('broadcast.inactive')} · {id}</label>)}</div>
          </div>
          <div className="bot-actions">
            <label>{tr('broadcast.time')} · {timezone}<Input type="time" required value={draft.send_time}
              onChange={e => setDraft({ ...draft, send_time: e.target.value })} /></label>
            <div role="group" aria-label={tr('broadcast.days')}>
              <b>{tr('broadcast.days')}</b>
              <div className="bot-actions">{week.map(day => <label key={day}>
                <input type="checkbox" checked={draft.weekdays.includes(day)}
                  onChange={() => setDraft({ ...draft, weekdays: toggle(draft.weekdays, day) })} />
                {weekday(day)}</label>)}</div>
            </div>
          </div>
          <label className="bot-toggle"><Switch type="button" checked={draft.menu_button}
            disabled={!menu_url && !draft.menu_button} aria-label={tr('broadcast.menuButton')}
            onCheckedChange={menu_button => setDraft({ ...draft, menu_button })} />{tr('broadcast.menuButton')}</label>
          {!menu_url && <p>{tr('errors.BOT_MENU_REQUIRED')}</p>}
          <label className="bot-toggle"><Switch type="button" checked={draft.active}
            onCheckedChange={active => setDraft({ ...draft, active })} />{tr('broadcast.active')}</label>
          <p>{tr('broadcast.hold')}</p>
          {message}
          <div className="bot-actions">
            <Button type="submit">{tr(busy ? 'bot.busy' : 'broadcast.save')}</Button>
            <Button type="button" className="outline-btn" onClick={() => setPreview(draft)}>{tr('broadcast.preview')}</Button>
            <Button type="button" className="outline-btn" onClick={() => { if (discard(true)) edit() }}>{tr('broadcast.cancel')}</Button>
          </div>
        </fieldset>
      </form> : <div className="details">
        {message}
        {!items.length && <p>{tr('broadcast.empty')}</p>}
        {items.map(item => <div key={item.id} className="bot-row">
          <div><h3>{item.name}</h3><p>{names(item)}</p></div>
          <div className="bot-actions">
            <Switch checked={item.active} disabled={busy} aria-label={tr('broadcast.active') + ' · ' + item.name}
              onCheckedChange={active => save({ ...item, active })} />
            <b>{item.send_time} · {week.filter(d => item.weekdays.includes(d)).map(weekday).join(', ')}</b>
          </div>
          <div>{tr('broadcast.next')} · {date(item.next)}<br />
            {tr('broadcast.last')} · {date(item.last?.at)} {item.last && result(item.last.state)}</div>
          <div className="bot-actions">
            <Button disabled={busy || !enabled || item.groups.some(id => !groups[id])}
              onClick={() => send(item)}>{tr('broadcast.send')}</Button>
            <Button className="outline-btn" disabled={busy} onClick={() => setPreview(item)}>{tr('broadcast.preview')}</Button>
            <Button disabled={busy} className="outline-btn" onClick={() => edit(item)}>{tr('broadcast.edit')}</Button>
            <Button disabled={busy} className="outline-btn" onClick={() => {
              if (window.confirm(tr('broadcast.deleteQuestion', { name: item.name })))
                void run(() => broadcastAction(item.id, item.revision), 'broadcast.removed')
            }}>{tr('broadcast.remove')}</Button>
          </div>
        </div>)}
      </div>}
    </section>
    {preview && <Modal title={tr('broadcast.preview')} close={() => setPreview(undefined)}>
      <div className="details broadcast-preview">
        {(photo || image(preview)) && <img src={photo || image(preview)} alt={tr('broadcast.photo')} />}
        <p>{preview.body}</p>
        {preview.menu_button && menu_url && <a className="button" href={menu_url} target="_blank" rel="noopener noreferrer">
          {query.data.menu_label}
        </a>}
      </div>
    </Modal>}
    <section className="panel">
      <div className="panel-head"><h2>{tr('broadcast.history')}</h2></div>
      <div className="details">
        {!history.data || history.error ? <State error={history.error} retry={() => history.refetch()} /> :
          history.data.length ? history.data.map(entry => <div className="bot-row" key={entry.id}>
            <b>{entry.name} · {entry.recipient} ({entry.chat})</b>
            <p>{date(entry.at)} · {tr(entry.manual ? 'broadcast.manual' : 'broadcast.auto')} · {result(entry.state)}
              {' · '}{tr('broadcast.attempts', { count: entry.attempts })}</p>
            {entry.failure && entry.failure !== 'in_flight' && <p>{result(entry.failure)}</p>}
          </div>) : <p>{tr('broadcast.noHistory')}</p>}
        <div className="bot-actions">
          <Button className="outline-btn" disabled={!page} onClick={() => setPage(page - 1)}>{tr('broadcast.before')}</Button>
          <Button className="outline-btn" disabled={history.data?.length !== 25}
            onClick={() => setPage(page + 1)}>{tr('broadcast.more')}</Button>
        </div>
      </div>
    </section>
  </div>
}
