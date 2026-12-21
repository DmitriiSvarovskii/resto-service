import { useEffect, useRef, useState } from 'react'
import { State } from '@/components/State'
import { Input } from '@/components/ui'
import { languages, renderMessage, tr } from '@/i18n'
import { text } from '@/features/catalog/model'
import { useLanguages, type Copy, type Translations } from './model'

type Item = { name: string; description?: string | null; is_active: boolean; translations?: Translations }
const original = '_original'

function status(value: Copy, descriptions: boolean): 'full' | 'partial' | 'empty' {
  if (!value.name?.trim()) return value.description == null ? 'empty' : 'partial'
  return descriptions && value.description == null ? 'partial' : 'full'
}

function Indicator({ code, value, descriptions }: { code: string; value: Copy; descriptions: boolean }) {
  const state = status(value, descriptions)
  const label = code === original ? tr('content.original') : code.toUpperCase()
  const hint = tr(`content.${state}`)
  return <span className={'copy-state ' + state} title={hint}>{label}
    <span aria-hidden="true">{state === 'full' ? ' ✓' : state === 'partial' ? ' ◐' : ' –'}</span>
    <span className="sr-only"> {hint}</span>
  </span>
}

export function Coverage({ item }: { item: Item }) {
  return <span className="copy-summary">{Object.keys(languages).map(code =>
    <Indicator key={code} code={code} value={item.translations?.[code] ?? {}} descriptions={'description' in item} />)}</span>
}

export function useContent(item: Item | undefined, active: boolean, descriptions = true) {
  const query = useLanguages()
  const [selected, select] = useState<string>()
  const [edits, set] = useState<Translations>({})
  const [error, show] = useState<{ code: string; message: string }>()
  const source = query.data?.source_language_code ?? original
  const codes = query.data?.languages.map(row => row.code) ?? []
  if (!codes.includes(source)) codes.unshift(source)
  const current = selected ?? source
  function raw(code: string): Copy {
    return code === source ? { name: item?.name ?? null, description: item?.description ?? null }
      : item?.translations?.[code] ?? {}
  }
  function read(code: string): Copy { return { ...raw(code), ...edits[code] } }
  function update(field: keyof Copy, value: string | null) {
    show(undefined)
    const next = { ...edits }
    const patch = { ...next[current], [field]: value }
    if ((raw(current)[field] ?? null) === value) delete patch[field]
    if (Object.keys(patch).length) next[current] = patch
    else delete next[current]
    set(next)
    return !!Object.keys(next).length
  }
  function required(code: string) {
    return code === source || (code === 'en' && active && (!item?.is_active || !!raw('en').name))
  }
  function fail(code: string, message: string) {
    select(code)
    show({ code, message })
    return false
  }
  function validate() {
    if (!query.data) return false
    for (const code of codes) {
      const value = read(code)
      if (required(code) && !value.name?.trim()) {
        return fail(code, code === 'en' && code !== source ? 'errors.ENGLISH_NAME_REQUIRED' : 'validation.enterAName')
      }
      for (const field of ['name', 'description'] as const) {
        const result = text(field === 'name' ? 200 : 2000).safeParse(value[field] ?? '')
        if (!result.success) return fail(code, result.error.issues[0].message)
      }
    }
    show(undefined)
    return true
  }
  function apply(body: Record<string, unknown>) {
    // Source fields are synchronized by the server. Never send a second copy.
    delete body.name
    delete body.description
    const changes: Translations = {}
    for (const [code, patch] of Object.entries(edits)) {
      const clean: Copy = {}
      if ('name' in patch) clean.name = patch.name?.trim() || null
      if ('description' in patch) clean.description = patch.description === '' ? '' : patch.description?.trim() || null
      if (code === source) Object.assign(body, clean)
      else changes[code] = clean
    }
    if (Object.keys(changes).length) body.translations = changes
  }
  function serverError(code: string) {
    if (code === 'ENGLISH_NAME_REQUIRED') fail('en', 'errors.ENGLISH_NAME_REQUIRED')
    if (code === 'SOURCE_NAME_REQUIRED') fail(source, 'errors.SOURCE_NAME_REQUIRED')
  }
  function reset() { set({}); show(undefined) }
  return { codes, current, read, select, update, required, source, error, validate, apply, serverError,
    reset, query, descriptions, dirty: !!Object.keys(edits).length, base: read(source) }
}

export function TranslationFields({ content }: { content: ReturnType<typeof useContent> }) {
  const { query, codes, current, read, update, required, descriptions, error } = content
  const alert = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (error?.code === current) alert.current?.focus()
  }, [error, current])
  if (!query.data) return <State error={query.error} retry={() => void query.refetch()} />
  const value = read(current)
  return <div className="copy-fields">
    <div role="group" className="copy-tabs" aria-label={tr('content.tabs')}>
      {codes.map(code => <button key={code} type="button" aria-pressed={current === code}
        onClick={() => content.select(code)}>
        <Indicator code={code} value={read(code)} descriptions={descriptions} />
      </button>)}
    </div>
    <p>{current === content.source ? tr('content.original') :
      query.data.languages.find(row => row.code === current)?.native_name}
      {current !== original && !query.data.languages.find(row => row.code === current)?.is_enabled &&
        ' · ' + tr('content.off')}</p>
    <label>{tr('catalog.name')}{required(current) && ' *'}
      <Input value={value.name ?? ''} aria-required={required(current)}
        onChange={event => update('name', event.target.value || null)} />
    </label>
    {descriptions && <>
      <label>{tr('catalog.description')}
        <textarea className="field" value={value.description ?? ''}
          onChange={event => update('description', event.target.value || null)} />
      </label>
      {!value.description && <>
        <label className="copy-blank"><input type="checkbox" checked={value.description === ''}
          onChange={event => update('description', event.target.checked ? '' : null)} />{tr('content.blank')}</label>
        {value.description == null && current !== original && <p>{tr('content.fallback')}</p>}
      </>}
    </>}
    {error?.code === current && <div ref={alert} tabIndex={-1} role="alert">{renderMessage(error.message)}</div>}
  </div>
}
