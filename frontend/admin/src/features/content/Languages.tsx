import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/http'
import { State } from '@/components/State'
import { Button, Switch } from '@/components/ui'
import { get, patch, guardSession } from '@/features/auth/session'
import { Message, type Notice } from '@/features/settings/Controls'
import { locale, num, tr } from '@/i18n'
import { exclusive } from '@/utils'
import { enabled, languageKey, languagePath, useLanguages, type Language, type Profile } from './model'

function settings(profile: Profile) {
  return { enabled_language_codes: enabled(profile), default_language_code: profile.default_language_code }
}
type Choices = ReturnType<typeof settings>
export type LanguageDraft = { before: Choices; values: Choices }

export function Languages({ draft, change, busy, pending }: {
  draft?: LanguageDraft; change: (draft?: LanguageDraft) => void; busy: boolean; pending: (value: boolean) => void
}) {
  const profile = useLanguages()
  const supported = useQuery({ queryKey: ['supported-languages'],
    queryFn: ({ signal }) => get<Language[]>('/languages', signal) })
  const client = useQueryClient()
  const [guard] = useState(exclusive)
  const [notice, notify] = useState<Notice>()
  if (!profile.data || !supported.data) return <section className="panel">
    <State error={profile.error ?? supported.error} retry={() => { void profile.refetch(); void supported.refetch() }} />
  </section>
  const data = profile.data
  const before = draft?.before ?? settings(data)
  const values = draft?.values ?? before
  const { enabled_language_codes: codes, default_language_code: main } = values
  const names = new Map(supported.data.map(row => [row.code, row.native_name]))
  function update(next: Choices) {
    notify(undefined)
    change(JSON.stringify(next) === JSON.stringify(before) ? undefined : { before, values: next })
  }
  function save() {
    return guard(async () => {
      if (!draft || busy) return
      const verify = guardSession()
      pending(true)
      notify(undefined)
      try {
        await client.cancelQueries({ queryKey: languageKey })
        verify()
        const result = await patch<Profile>(languagePath, values, before)
        verify()
        await client.cancelQueries({ queryKey: languageKey })
        verify()
        client.setQueryData(languageKey, result)
        change()
        notify({ text: 'content.saved' })
      } catch (error) {
        void client.invalidateQueries({ queryKey: languageKey })
        notify({ error: true, text: error instanceof ApiError ? error.message : 'catalog.couldNotSaveChanges' })
      } finally { pending(false) }
    })
  }
  return <section className="panel">
    <header className="panel-head"><h2>{tr('content.title')}</h2></header>
    <div className="settings-body">
      <div className="line">{tr('content.source')}<b>{names.get(data.source_language_code ?? '') ?? tr('content.unknown')}</b></div>
      <label>{tr('content.main')}
        <select className="field" disabled={busy} value={main}
          onChange={event => update({ ...values, default_language_code: event.target.value })}>
          {codes.map(code => <option key={code} value={code}>{names.get(code) ?? code}</option>)}
        </select>
      </label>
      <p>{tr('content.hint')}</p>
      {data.languages.map(row => {
        const on = codes.includes(row.code)
        return <div key={row.code}>
          <div className="line"><b>{row.native_name}</b>
            <span>{tr(on ? 'content.on' : 'content.off')}</span>
            <Switch type="button" aria-label={row.native_name} checked={on}
              disabled={busy || row.code === 'en' || row.code === main}
              onCheckedChange={checked => update({ ...values, enabled_language_codes: checked
                ? [...codes, row.code].sort() : codes.filter(code => code !== row.code) })} />
          </div>
          <p>{tr('content.stats', { filled: num(row.translated), total: num(row.total), missing: num(row.missing),
            percent: new Intl.NumberFormat(locale(), { style: 'percent', maximumFractionDigits: 2 }).format(row.percent / 100) })}</p>
        </div>
      })}
      <Message notice={notice} />
      <div className="line">
        <Button type="button" className="outline-btn" disabled={busy || !draft}
          onClick={() => { change(); notify(undefined) }}>{tr('catalog.reset')}</Button>
        <Button type="button" disabled={busy || !draft} onClick={() => void save()}>
          {busy ? tr('catalog.saving') : tr('catalog.save')}
        </Button>
      </div>
    </div>
  </section>
}
