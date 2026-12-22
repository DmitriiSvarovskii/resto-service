import { useRef, useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/http'
import { State } from '@/components/State'
import { Button, Input, Switch } from '@/components/ui'
import { get, notificationAction, write } from '@/features/auth/session'
import { discard, useDraft } from '@/hooks/useDraft'
import i18n, { renderMessage, tr, type Key } from '@/i18n'
import { Link, useSearchParams } from 'react-router-dom'
import { Broadcasts } from './Broadcasts'
import './notifications.css'

type Admin = { name: string; telegram_id: string; active: boolean; personal_notifications: boolean; manage_orders: boolean }
type Group = { name: string; chat_id: string; active: boolean; kind: 'admin' | 'guest' }
type Config = { welcome_message: string; menu_url: string | null; revision: number; enabled: boolean; token_configured: boolean; administrators: Admin[]; groups: Group[] }
const path = '/notifications'
const queryKey = ['notifications'] as const

function Toggle({ label, value, change }: { label: Key; value: boolean; change: (value: boolean) => void }) {
  return <label className="bot-toggle"><Switch type="button" checked={value} aria-label={tr(label)}
    onCheckedChange={change} />{tr(label)}</label>
}

function Panel({ title, children, add }: { title: Key; children: ReactNode; add?: ReactNode }) {
  return <section className="panel">
    <div className="panel-head"><h2>{tr(title)}</h2>{add}</div>
    <div className="details">{children}</div>
  </section>
}

export default function Notifications() {
  const [params] = useSearchParams()
  const broadcasts = params.get('tab') === 'broadcasts'
  return <>
    <div className="bot-actions broadcast-tabs">
      <Link className={broadcasts ? 'button outline-btn' : 'button'} to="/notifications"
        aria-current={!broadcasts ? 'page' : undefined}>{tr('broadcast.settings')}</Link>
      <Link className={broadcasts ? 'button' : 'button outline-btn'} to="/notifications?tab=broadcasts"
        aria-current={broadcasts ? 'page' : undefined}>{tr('broadcast.title')}</Link>
    </div>
    {broadcasts ? <Broadcasts /> : <BotSettings />}
  </>
}

function BotSettings() {
  const cache = useQueryClient()
  const query = useQuery({ queryKey, queryFn: ({ signal }) => get<Config>(path, signal) })
  const [draft, setDraft] = useState<Config>()
  const [token, setToken] = useState('')
  const [testMenu, setTestMenu] = useState(false)
  const [busy, setBusy] = useState(false)
  const sending = useRef(false)
  const [notice, setNotice] = useState<{ text: string; error?: boolean }>()
  const form = draft ?? query.data
  useDraft(!!draft, busy)
  if (!form) return <State error={query.error} retry={() => query.refetch()} />
  const { revision, enabled, welcome_message, menu_url, token_configured, administrators, groups } = form
  const secret = token.trim() || undefined
  const canTest = !draft && token_configured
  function update(changes: Partial<Config>) {
    setNotice(undefined)
    setDraft({ ...form!, ...changes })
  }
  async function run(action: () => Promise<void>, success?: Key) {
    if (sending.current) return
    sending.current = true
    setBusy(true)
    setNotice(undefined)
    try {
      await action()
      if (success) setNotice({ text: success })
    } catch (error) {
      setNotice({ error: true, text: error instanceof ApiError ? error.message : 'errors.unknown' })
    } finally {
      sending.current = false
      setBusy(false)
    }
  }
  function save() {
    if (!welcome_message.trim() || [...welcome_message].length > 4096) {
      setNotice({ text: 'bot.invalidWelcome', error: true })
      return
    }
    if (menu_url && !/^https:\/\/t\.me\/[A-Za-z][A-Za-z0-9_]{3,31}(?:\/[A-Za-z0-9_]{1,64})?\?startapp$/.test(menu_url)) {
      setNotice({ text: 'bot.menuHint', error: true })
      return
    }
    const ids = [...administrators.map(a => a.telegram_id), ...groups.map(g => g.chat_id)]
    if (new Set(ids).size !== ids.length || ids.some(id => Math.abs(Number(id)) >= 2 ** 52)
        || [...administrators, ...groups].some(item => !item.name.trim())) {
      setNotice({ text: 'bot.invalid', error: true })
      return
    }
    void run(async () => {
      const result = await write<Config>('put', path, {
        revision, enabled, welcome_message, menu_url, administrators, groups, token: secret,
      })
      await cache.cancelQueries({ queryKey })
      cache.setQueryData(queryKey, result)
      if (result.menu_url !== query.data?.menu_url) void cache.invalidateQueries({ queryKey: ['/broadcasts'] })
      setToken('')
      setDraft(undefined)
    }, 'bot.saved')
  }
  function test(chat_id: string, allowed: boolean) {
    return <Button type="button" className="outline-btn" disabled={!canTest || !allowed}
      onClick={() => run(() => notificationAction('test', {
        revision, chat_id, language: i18n.language, menu_button: !!menu_url && testMenu,
      }), 'bot.sent')}>
      {tr('bot.test')}
    </Button>
  }
  return <form className="bot-form" onSubmit={event => { event.preventDefault(); save() }}>
    <fieldset disabled={busy}>
      <Panel title="bot.bot">
        <Toggle label="bot.enabled" value={enabled} change={enabled => update({ enabled })} />
        <label>{tr('bot.token')}
          <Input type="password" autoComplete="new-password" maxLength={256} value={token}
            required={enabled && !token_configured} placeholder={tr(token_configured ? 'bot.savedToken' : 'bot.noToken')}
            onChange={e => { setToken(e.target.value); update({}) }} />
        </label>
        <div><Button type="button" className="outline-btn" disabled={!secret && !token_configured}
          onClick={() => run(() => notificationAction('check', { revision, token: secret }), 'bot.ok')}>
          {tr('bot.check')}</Button></div>
        <label>{tr('bot.menuUrl')}
          <Input type="url" maxLength={128} value={menu_url ?? ''} placeholder="https://t.me/your_bot?startapp"
            onChange={e => update({ menu_url: e.target.value.trim() || null })} />
        </label>
        <p>{tr('bot.menuHint')}</p>
        {menu_url && <Toggle label="bot.testMenu" value={testMenu} change={setTestMenu} />}
        <p>{tr('bot.scope')}</p><p>{tr('bot.hint')}</p>
      </Panel>
      <Panel title="bot.welcome">
        <label>{tr('bot.start')}
          <textarea className="field" rows={4} required value={welcome_message}
            onChange={e => update({ welcome_message: e.target.value })} />
        </label>
        <span>{[...welcome_message].length} / 4096</span>
      </Panel>
      <Panel title="bot.admins" add={<Button type="button" className="outline-btn" disabled={administrators.length >= 100}
        onClick={() => update({ administrators: [...administrators, { name: '', telegram_id: '', active: true,
          personal_notifications: true, manage_orders: false }] })}>{tr('bot.addAdmin')}</Button>}>
        {!administrators.length && <p>{tr('bot.empty')}</p>}
        {administrators.map((item, index) => {
          const change = (fields: Partial<Admin>) => update({ administrators: administrators.map(
            (row, i) => i === index ? { ...row, ...fields } : row) })
          return <div className="bot-row" key={index}>
            <div className="bot-fields">
              <label>{tr('bot.name')}<Input required maxLength={100} value={item.name}
                onChange={e => change({ name: e.target.value })} /></label>
              <label>{tr('bot.id')}<Input required inputMode="numeric" pattern="[1-9][0-9]{0,15}" value={item.telegram_id}
                onChange={e => change({ telegram_id: e.target.value.trim() })} /></label>
            </div>
            <div className="bot-actions">
              <Toggle label="bot.active" value={item.active} change={active => change({ active })} />
              <Toggle label="bot.personal" value={item.personal_notifications} change={personal_notifications => change({ personal_notifications })} />
              <Toggle label="bot.manage" value={item.manage_orders} change={manage_orders => change({ manage_orders })} />
            </div>
            <div className="bot-actions">{test(item.telegram_id, item.active && item.personal_notifications)}
              <Button type="button" className="outline-btn" onClick={() => update({
                administrators: administrators.filter((_, i) => i !== index) })}>{tr('bot.remove')}</Button>
            </div>
          </div>
        })}
      </Panel>
      <Panel title="bot.groups" add={<Button type="button" className="outline-btn" disabled={groups.length >= 100}
        onClick={() => update({ groups: [...groups, { name: '', chat_id: '', kind: 'admin', active: true }] })}>
        {tr('bot.addGroup')}</Button>}>
        {!groups.length && <p>{tr('bot.empty')}</p>}
        {groups.map((item, index) => {
          const change = (fields: Partial<Group>) => update({ groups: groups.map(
            (row, i) => i === index ? { ...row, ...fields } : row) })
          return <div className="bot-row" key={index}>
            <div className="bot-fields">
              <label>{tr('bot.groupName')}<Input required maxLength={100} value={item.name}
                onChange={e => change({ name: e.target.value })} /></label>
              <label>{tr('bot.chat')}<Input required pattern="-[1-9][0-9]{0,15}" value={item.chat_id}
                onChange={e => change({ chat_id: e.target.value.trim() })} /></label>
              <label>{tr('bot.kind')}<select className="field" value={item.kind}
                onChange={e => change({ kind: e.target.value === 'guest' ? 'guest' : 'admin' })}>
                <option value="admin">{tr('bot.admin')}</option><option value="guest">{tr('bot.guest')}</option>
              </select></label>
            </div>
            <div className="bot-actions">
              <Toggle label="bot.active" value={item.active} change={active => change({ active })} />
              {test(item.chat_id, item.active)}
              <Button type="button" className="outline-btn" onClick={() => update({
                groups: groups.filter((_, i) => i !== index) })}>{tr('bot.remove')}</Button>
            </div>
          </div>
        })}
      </Panel>
      <div className="panel bot-actions bot-save">
        {notice && <div role={notice.error ? 'alert' : 'status'} className={notice.error ? 'notice danger' : 'notice'}>
          {renderMessage(notice.text)}</div>}
        <Button type="button" className="outline-btn" onClick={async () => {
          if (!discard(!!draft)) return
          await run(async () => {
            const latest = await query.refetch()
            if (latest.error) throw latest.error
            setDraft(undefined)
            setToken('')
          })
        }}>{tr('bot.reload')}</Button>
        <Button type="submit" disabled={!draft}>{tr(busy ? 'bot.busy' : 'bot.save')}</Button>
      </div>
    </fieldset>
  </form>
}
