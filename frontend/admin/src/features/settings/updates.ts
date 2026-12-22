import { changed } from '@/features/content/conflict'
import { ApiError } from '@/api/http'
import type { QueryClient } from '@tanstack/react-query'
import type { Body, Flag, Restaurant, Settings, Update } from './model'

export const restaurantKey = ['restaurant'] as const
export const flagPatch = (key: Flag, value: boolean) => ({ [key]: value })

export function checkConflict(update: Update, latest: Restaurant) {
  const source: Body = update.block === 'info' ? { ...latest } : { ...latest.settings }
  if (changed(update.before, source, update.body)) {
    throw new ApiError(409, 'SETTINGS_CHANGED')
  }
}

export async function confirmed(client: QueryClient, result: Restaurant | Settings, verify?: () => void) {
  await client.cancelQueries({ queryKey: restaurantKey })
  verify?.()
  const previous = client.getQueryData<Restaurant>(restaurantKey)
  client.setQueriesData<Restaurant>({ queryKey: restaurantKey }, current =>
    !current ? current : 'settings' in result ? result : { ...current, settings: result })
  // Reconcile on next mount without reloading the confirmed payload in the open form.
  await client.invalidateQueries({ queryKey: restaurantKey, refetchType: 'none' })
  if ('settings' in result && previous?.timezone !== result.timezone) {
    await client.invalidateQueries({ queryKey: ['analytics'] })
    void client.invalidateQueries({ queryKey: ['/broadcasts'], exact: true })
  }
}
