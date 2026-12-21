import type { Profile, Translations } from './model'

// Compare only the fields being written, including nested translation patches.
export function changed(before: object, latest: Record<string, unknown>, body: object) {
  return Object.keys(body).some(field => {
    const old = Reflect.get(before, field)
    if (field === 'working_hours' || field === 'delivery_areas') return JSON.stringify(old) !== JSON.stringify(latest[field])
    if (field === 'translations') {
      const current = latest.translations as Translations
      return Object.entries(Reflect.get(body, field) as Translations).some(([code, patch]) =>
        Object.keys(patch).some(key =>
          (old?.[code]?.[key] ?? null) !== (Reflect.get(current[code] ?? {}, key) ?? null)))
    }
    if (field === 'enabled_language_codes') {
      const codes = (latest.languages as Profile['languages']).filter(row => row.is_enabled).map(row => row.code).sort()
      return JSON.stringify(old) !== JSON.stringify(codes)
    }
    return old !== latest[field]
  })
}
