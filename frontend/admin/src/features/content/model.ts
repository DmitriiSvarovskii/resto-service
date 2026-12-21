import { useQuery } from '@tanstack/react-query'
import { get } from '@/features/auth/session'

export type Copy = { name?: string | null; description?: string | null }
export type Translations = Record<string, Copy>
export type Language = { code: string; native_name: string }
export type Profile = {
  source_language_code: string | null
  default_language_code: string
  languages: (Language & { is_enabled: boolean; total: number; translated: number; missing: number; percent: number })[]
}
export const languageKey = ['content-languages'] as const
export const languagePath = '/restaurant/languages'
export function useLanguages() {
  return useQuery({
    queryKey: languageKey,
    queryFn: ({ signal }) => get<Profile>(languagePath, signal),
    refetchOnWindowFocus: true,
  })
}
export function enabled(profile: Profile) {
  return profile.languages.filter(row => row.is_enabled).map(row => row.code).sort()
}
