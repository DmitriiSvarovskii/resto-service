import { currentLanguage, tr } from '../../i18n'
import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RequestError, session, type Profile } from '../../api/client'
import { Button, Notice } from '../../components/ui'
import { telegram } from './telegram'

const account = session(() => telegram()?.initData)

export interface Account { client_language_code?: Profile['client_language_code']; id: string; phone?: string | null; client: ReturnType<typeof session> }

function LocalAccess({ login }: { login: (value: Account) => void }) {
  const [status, set] = useState<{ name?: string }>()
  const [busy, wait] = useState(false)
  const local = useRef('')
  const client = useRef<ReturnType<typeof session> | null>(null)
  return <details className="local pad">
    <summary>{status ? status.name ? tr('auth.signed', { name: status.name }) : tr('auth.localError') : tr('auth.test')}</summary>
    <form onSubmit={async event => {
      event.preventDefault()
      if (busy || local.current) return
      const panel = event.currentTarget.closest('details')
      const input = event.currentTarget.elements.namedItem('data') as HTMLInputElement
      const raw = input.value.trim()
      input.value = ''
      wait(true)
      try {
        const data = raw.startsWith('{') ? JSON.parse(raw).initData : raw
        if (typeof data !== 'string' || !data) throw new Error()
        local.current = data
        client.current = session(() => local.current)
        const profile = await client.current.profile()
        login({ client: client.current, id: profile.id, client_language_code: profile.client_language_code, phone: profile.phone })
        set({ name: profile.first_name })
        if (panel) panel.open = false
      } catch {
        set({})
      } finally {
        local.current = ''
        wait(false)
      }
    }}>
      <input type="password" autoComplete="off" name="data" aria-label={tr('auth.data')} placeholder={tr('auth.json')} required />
      <Button type="submit" disabled={busy}>{tr('auth.login')}</Button>
    </form>
  </details>
}

const automatic = import.meta.env.DEV && import.meta.env.LOCAL_LOGIN === true &&
  location.origin === 'http://127.0.0.1:5174' && !telegram()
  ? session(async () => {
      const result = await fetch('/_local/login', {
        method: 'POST', headers: { 'X-Local-Login': '1', 'Accept-Language': currentLanguage() }, cache: 'no-store', redirect: 'error',
      })
      if (!result.ok) throw new RequestError(503)
      return (await result.json()).initData as string
    }) : undefined

export function useAccess() {
  const [local, login] = useState<Account>()
  const app = telegram()
  const profile = useQuery({
    queryKey: ['profile'], enabled: !!app || !!automatic, staleTime: 60000,
    queryFn: () => (automatic ?? account).profile(),
  })
  const testing = !app && import.meta.env.DEV && location.origin === 'http://127.0.0.1:5174' &&
    new URLSearchParams(location.search).get('local') === '1'
  const blocked = profile.error instanceof RequestError && [401, 403, 422].includes(profile.error.status)
  const prompt = automatic ? tr('auth.check') : testing ? tr('auth.local') : tr('auth.telegram')
  const access = automatic ? <div className="test-badge">{tr('auth.testMode')}
    {profile.error && <Notice retry={() => profile.refetch()}>{tr('auth.server')}</Notice>}
  </div> : testing ? <LocalAccess login={login} /> : !app
    ? <p className="hint pad">{tr('auth.open')}</p>
    : profile.error && <Notice retry={blocked ? undefined : () => profile.refetch()}>
        {blocked ? tr('auth.reopen') : tr('auth.profile')}
      </Notice>
  const user = app || automatic ? profile.data && (!blocked || !!automatic)
    ? { id: profile.data.id, client_language_code: profile.data.client_language_code, phone: profile.data.phone, client: automatic ?? account } : undefined : local
  return { user, access, prompt }
}
