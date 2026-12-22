import { useQuery } from '@tanstack/react-query'
import { tr } from '../../i18n'
import type { Account } from '../auth/Access'
import { useBasket } from '../cart/useCart'
import { rupees } from '../catalog/model'
import type { DeliveryArea, Mode, Restaurant } from '../restaurant/Restaurant'
import { consistent, type Preview } from './model'

export interface AreaChoice {
  options: DeliveryArea[]
  selected?: DeliveryArea
  choose: (id: string) => void
}

export function AreaSelect({ choice }: { choice: AreaChoice }) {
  return <label className="area-select">{tr('area.label')}
    <select value={choice.selected?.id ?? ''} required onChange={e => choice.choose(e.target.value)}>
      <option disabled value="">{tr('area.choose')}</option>
      {choice.options.map(area => <option key={area.id} value={area.id}>
        {area.name} · {rupees(area.fee)}
      </option>)}
    </select>
  </label>
}

export function usePreview(user: Account | undefined, mode: Mode, place: Restaurant | undefined,
  area: AreaChoice | undefined, enabled: boolean) {
  const { data, refresh, pending } = useBasket()
  const id = area?.selected?.id
  return useQuery({
    queryKey: ['preview', user?.id, pending ? 'syncing' : mode, data?.version, data?.subtotal, data?.issues,
      place?.settings.delivery_pricing_mode, id, area?.selected?.fee,
      place?.settings.delivery_fee, place?.settings.minimum_delivery_order_amount],
    enabled: enabled && !pending && !!user && !!data?.items.length && (!area || !!id),
    // On focus/reconnect cart revalidation runs first, then enabled restarts the quote.
    staleTime: 0, gcTime: 0, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
    queryFn: async ({ signal }) => {
      const result = await user!.client.authorized<Preview>('post', '/orders/preview', {
        fulfillment_type: mode, ...(id ? { delivery_area_id: id } : {}),
      }, signal)
      if ((result.delivery_area_id ?? undefined) !== id) throw new Error('Unexpected delivery area')
      if (!signal.aborted && data && !consistent(data, result, mode)) {
        await refresh({ cancelRefetch: false })
      }
      return result
    },
  })
}
