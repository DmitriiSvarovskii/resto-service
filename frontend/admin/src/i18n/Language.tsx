import { useTranslation } from 'react-i18next'
import { isLanguage, languages, tr, type Language as LanguageCode } from './index'
import { selectLanguage, usePreference } from './preferences'

export function Language({ account = false }: { account?: boolean }) {
  const { i18n } = useTranslation()
  const { choice, saving, failed } = usePreference()
  return <div className="language-control">
    {account ? <label>{tr('language.label')}
      <select className="field" value={choice ?? ''} onChange={event => {
        const value = event.target.value
        selectLanguage(isLanguage(value) ? value : null)
      }}>
        <option value="">{tr('language.auto')}</option>
        {Object.entries(languages).map(([code, name]) =>
          <option value={code} key={code} lang={code}>{name}</option>)}
      </select>
    </label> : <div className="language-options" role="group" aria-label={tr('language.label')}>
      {(Object.keys(languages) as LanguageCode[]).map(code =>
        <button type="button" key={code} lang={code} title={languages[code]}
          aria-label={languages[code]} aria-pressed={i18n.language === code}
          onClick={() => selectLanguage(code)}>{code.toUpperCase()}</button>)}
    </div>}
    {account && saving && <span role="status">{tr('language.saving')}</span>}
    {failed && <span role="alert">{tr('language.failed')}{' '}
      <button type="button" className="link" onClick={() => selectLanguage(choice)}>
        {tr('navigation.retry')}
      </button>
    </span>}
  </div>
}
