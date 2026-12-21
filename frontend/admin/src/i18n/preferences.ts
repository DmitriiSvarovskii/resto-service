import { useSyncExternalStore } from 'react'
import i18n, { browserLanguage, isLanguage, localChoice, storeChoice, type Choice } from './index'

type Save = (choice: Choice) => Promise<void>
type State = { choice: Choice; saving: boolean; failed: boolean }
let state: State = { choice: localChoice(), saving: false, failed: false }
let owner: string | undefined
let pendingLogin: Choice | undefined
let revision = 0
let save: Save | undefined
const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
export function usePreference() {
  return useSyncExternalStore(subscribe, () => state)
}

function display(choice: Choice, saving = false, failed = false) {
  state = { choice, saving, failed }
  const next = choice ?? browserLanguage()
  if (i18n.language !== next) void i18n.changeLanguage(next)
  listeners.forEach(listener => listener())
}

export function selectLanguage(choice: Choice) {
  storeChoice(choice)
  const attempt = ++revision
  if (!owner || !save) {
    pendingLogin = choice
    display(choice)
    return
  }
  display(choice, true)
  // Writes are serialized by the existing session lock.
  void save(choice).then(() => {
    if (revision === attempt) display(choice)
  }, () => {
    if (revision === attempt) display(choice, false, true)
  })
}

export function bindLanguage(
  user: { id: string; admin_language_code?: Choice } | undefined,
  persist: Save, login = false,
) {
  if (!user) {
    if (owner) {
      revision++
      owner = undefined
      save = undefined
      pendingLogin = undefined
      display(localChoice())
    }
    return
  }
  if (owner === user.id && !login && (state.saving || state.failed)) return
  revision++
  owner = user.id
  save = persist
  const explicit = login ? pendingLogin : undefined
  pendingLogin = undefined
  const saved = isLanguage(user.admin_language_code) ? user.admin_language_code : null
  if (explicit !== undefined && explicit !== saved) selectLanguage(explicit)
  else display(saved)
}
