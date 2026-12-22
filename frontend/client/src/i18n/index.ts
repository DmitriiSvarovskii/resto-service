import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import { telegram } from '../features/auth/telegram'
import ru from './locales/ru.json'
import en from './locales/en.json'

export type Language = 'ru' | 'en'
export type Key = keyof typeof en | 'orders.more' | 'orders.units'
const storageKey = 'resto.client.language'

export function automatic(): Language {
  const app = telegram()
  const code = app ? app.initDataUnsafe?.user?.language_code : globalThis.navigator?.language
  if (typeof code !== 'string') return 'en'
  try {
    const [tag] = Intl.getCanonicalLocales(code.trim().replaceAll('_', '-'))
    return tag?.split('-')[0] === 'ru' ? 'ru' : 'en'
  } catch { return 'en' }
}

function readGuest(): Language | undefined {
  try {
    const value = localStorage.getItem(storageKey)
    if (value === 'ru' || value === 'en') return value
  } catch { /* The in-memory choice is sufficient for this session. */ }
}

export let guest = readGuest()
export function rememberGuest(language?: Language) {
  guest = language
  try {
    if (language) localStorage.setItem(storageKey, language)
    else localStorage.removeItem(storageKey)
  } catch { /* WebView storage may be disabled. */ }
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, ru: { translation: ru } },
  supportedLngs: ['ru', 'en'], lng: guest ?? automatic(), fallbackLng: 'en',
  initAsync: false, keySeparator: false, interpolation: { escapeValue: false },
})

export const currentLanguage = (): Language => i18n.language === 'ru' ? 'ru' : 'en'
export const locale = () => currentLanguage() === 'ru' ? 'ru-RU' : 'en-US'
const numbers = { ru: new Intl.NumberFormat('ru-RU'), en: new Intl.NumberFormat('en-US') }
export const num = (value: number) => numbers[currentLanguage()].format(value)
export const coordinate = (value: number) => new Intl.NumberFormat(locale(), { maximumFractionDigits: 6 }).format(value)
export function tr(key: Key, values: Record<string, string | number> = {}): string {
  return i18n.t(key, values)
}
export function display(language: Language) {
  if (currentLanguage() !== language) void i18n.changeLanguage(language)
}
function updateDocument() {
  if (typeof document === 'undefined') return
  document.documentElement.lang = currentLanguage()
  document.title = tr('common.title')
}
i18n.on('languageChanged', updateDocument)
updateDocument()
