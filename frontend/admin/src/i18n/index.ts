import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import ru from './locales/ru.json'

export const languages = { ru: 'Русский', en: 'English' } as const
export type Language = keyof typeof languages
export type Choice = Language | null
export type Key = keyof typeof en | 'analytics.units'
const storageKey = 'resto.admin.language'

export function isLanguage(value: unknown): value is Language {
  return typeof value === 'string' && Object.hasOwn(languages, value)
}

export function browserLanguage(): Language {
  const code = globalThis.navigator?.language?.trim().toLowerCase().split(/[-_]/)[0]
  return isLanguage(code) ? code : 'en'
}

export function localChoice(): Choice {
  try {
    const value = localStorage.getItem(storageKey)
    return isLanguage(value) ? value : null
  } catch { return null }
}

export function storeChoice(value: Choice) {
  try {
    if (value) localStorage.setItem(storageKey, value)
    else localStorage.removeItem(storageKey)
  } catch { /* The active selection still works in memory. */ }
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, ru: { translation: ru } },
  supportedLngs: Object.keys(languages), lng: localChoice() ?? browserLanguage(),
  fallbackLng: 'en', keySeparator: false, initAsync: false,
  interpolation: { escapeValue: false },
})

export const locale = () => i18n.language === 'ru' ? 'ru-RU' : 'en-US'
export const num = (value: number | bigint) => new Intl.NumberFormat(locale()).format(value)
type Values = Record<string, string | number>
export function tr(key: Key, values: Values = {}): string {
  return i18n.t(key, values)
}

// RHF, Zod and the existing notice state carry strings. Resolve them at render time.
export function msg(key: Key, values: Values) {
  return JSON.stringify([key, values])
}

export function renderMessage(value?: string) {
  if (value && Object.hasOwn(en, value)) return tr(value as Key)
  if (value?.startsWith('[')) {
    try {
      const [key, params] = JSON.parse(value) as [Key, Values]
      if (Object.hasOwn(en, key)) {
        const values: Values = {}
        for (const [field, raw] of Object.entries(params)) {
          if (field === 'status') values.status = tr(('status.' + raw) as Key)
          else if (field === 'reason') values.reason = tr(raw as Key)
          else values[field] = typeof raw === 'number' ? num(raw) : raw
        }
        return tr(key, values)
      }
    } catch { /* Never display unrecognized errors verbatim. */ }
  }
  return tr('validation.invalid')
}

export function apiKey(code: string, status: number): Key {
  for (const key of ['errors.' + code, 'errors.HTTP_' + status]) {
    if (Object.hasOwn(en, key)) return key as Key
  }
  return 'errors.unknown'
}

function documentLanguage() {
  if (typeof document === 'undefined') return
  document.documentElement.lang = i18n.language
  document.title = tr('common.title')
}
i18n.on('languageChanged', documentLanguage)
documentLanguage()
export default i18n
