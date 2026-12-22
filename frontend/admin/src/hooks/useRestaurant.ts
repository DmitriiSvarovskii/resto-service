import { ApiError } from '@/api/http'
import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { get, guardSession, patch } from '@/features/auth/session'
import { checkConflict, confirmed, restaurantKey } from '@/features/settings/updates'
import type { Restaurant, Settings, Update } from '@/features/settings/model'

export function useRestaurant() {
  return useQuery({
    queryKey: restaurantKey,
    queryFn: ({ signal }) => get<Restaurant>('/restaurant', signal),
    refetchOnWindowFocus: 'always',
  })
}

export function useUpdateRestaurant() {
  const client = useQueryClient()
  const pending = useIsMutating({ mutationKey: restaurantKey }) > 0
  const mutation = useMutation({
    mutationKey: restaurantKey, retry: false, networkMode: 'always', gcTime: 0,
    onError: error => {
      if (error instanceof ApiError && error.uncertain) {
        void client.invalidateQueries({ queryKey: restaurantKey })
        void client.invalidateQueries({ queryKey: ['analytics'] })
      }
    },
    mutationFn: async ({ update, verify }: { update: Update; verify: () => void }) => {
      verify()
      await client.cancelQueries({ queryKey: restaurantKey })
      verify()
      const latest = await client.fetchQuery({
        queryKey: restaurantKey, staleTime: 0, retry: false, networkMode: 'always',
        queryFn: ({ signal }) => get<Restaurant>('/restaurant', signal),
      })
      verify()
      checkConflict(update, latest)
      const result = await patch<Restaurant | Settings>(
        update.block === 'info' ? '/restaurant' : '/settings', update.body)
      await confirmed(client, result, verify)
    },
  })
  async function save(update: Update) {
    // The header and settings page have separate buttons for the same resource.
    if (client.isMutating({ mutationKey: restaurantKey })) throw new ApiError(409, 'SAVE_PENDING')
    await mutation.mutateAsync({ update, verify: guardSession() })
  }
  return { pending, save }
}
