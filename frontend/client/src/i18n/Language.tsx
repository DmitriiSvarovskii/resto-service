import { createContext, useContext, useLayoutEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Profile } from '../api/client'
import type { Account } from '../features/auth/Access'
import { automatic, currentLanguage, display, guest, rememberGuest, tr, type Language } from './index'

type Preference = { choose: (value: Language) => void; failed: boolean }
export const LanguageContext = createContext<Preference | null>(null)

export function useLanguage(user?: Account): Preference {
  useTranslation()
  const [failed, fail] = useState(false)
  const owner = useRef<Account | undefined>(undefined)
  const revision = useRef(0)
  const queue = useRef(Promise.resolve())
  const id = user?.id
  const client = user?.client
  const saved = user?.client_language_code

  function save(account: Account, value: Language) {
    const ticket = ++revision.current
    fail(false)
    // Keep writes ordered. A queued choice may already have been superseded.
    queue.current = queue.current.then(async () => {
      if (ticket !== revision.current) return
      try {
        const profile = await account.client.authorized<Profile>('patch', '/users/me/language', { language_code: value })
        if (ticket !== revision.current) return
        if (profile.id !== account.id || profile.client_language_code !== value) fail(true)
      } catch {
        if (ticket === revision.current) fail(true)
      }
    })
  }

  useLayoutEffect(() => {
    // Background profile reads must not undo a newer selection.
    if (owner.current?.id === id && owner.current?.client === client) return
    revision.current++
    fail(false)
    if (!id || !client) {
      owner.current = undefined
      display(guest ?? automatic())
      return
    }
    const account = { id, client }
    owner.current = account
    const explicit = guest
    // Once claimed, an unsuccessful write belongs only to this session.
    if (explicit) rememberGuest()
    display(explicit ?? (saved === 'ru' || saved === 'en' ? saved : automatic()))
    if (explicit && explicit !== saved) save(account, explicit)
  }, [id, client, saved])

  function choose(value: Language) {
    display(value)
    if (owner.current) save(owner.current, value)
    else rememberGuest(value)
  }
  return { choose, failed }
}

export function LanguageSwitch() {
  const pref = useContext(LanguageContext)
  useTranslation()
  if (!pref) return null
  return <div className="lang-box">
    <div role="group" aria-label={tr('common.language')} className="lang-options">
      {(['ru', 'en'] as const).map(code => <button key={code} type="button" aria-label={tr(code === 'ru' ? 'common.ru' : 'common.en')}
        aria-pressed={currentLanguage() === code} onClick={() => pref.choose(code)}>
        {code.toUpperCase()}
      </button>)}
    </div>
    {pref.failed && <button className="lang-retry" type="button" onClick={() => pref.choose(currentLanguage())}>
      <span role="status">{tr('common.unsaved')}</span> {tr('common.retry')}
    </button>}
  </div>
}
