export const statuses = {
  NEW: ['status.NEW', 'primary'], CONFIRMED: ['status.CONFIRMED', 'primary'],
  PREPARING: ['status.PREPARING', 'warning'], READY: ['status.READY', 'success'],
  OUT_FOR_DELIVERY: ['status.OUT_FOR_DELIVERY', 'warning'], COMPLETED: ['status.COMPLETED', 'success'],
  CANCELLED: ['status.CANCELLED', 'danger'], REJECTED: ['status.REJECTED', 'danger'],
} as const
export const methods = { DELIVERY: 'method.DELIVERY', DINE_IN: 'method.DINE_IN' } as const

export interface Order {
  id: string
  order_number: number
  created_at: string
  customer_name: string
  customer_phone: string
  status: keyof typeof statuses
  fulfillment_type: keyof typeof methods
  total: string
  subtotal: string
  delivery_fee: string
  delivery_address: string | null
  table_number: string | null
}

export interface OrderPage {
  items: Order[]
  total: number
  page: number
  total_pages: number
}

export interface Detail extends Order {
  delivery_area_name: string | null
  delivery_area_id: string | null
  allowed_transitions: Status[]
  currency: string
  updated_at: string
  cancelled_at: string | null
  cancellation_deadline_at: string
  can_cancel: boolean
  delivery_latitude: string | null
  delivery_longitude: string | null
  customer_comment: string | null
  courier_comment: string | null
  cancellation_reason: string | null
  rejection_reason: string | null
  items: {
    id: string
    product_name: string
    quantity: number
    product_price: string
    modifiers_total: string
    unit_total: string
    item_total: string
    modifiers: { id: string; modifier_name: string; modifier_group_name: string; price_delta: string }[]
  }[]
}

export type Status = keyof typeof statuses

export interface HistoryEntry {
  previous_status: Status | null
  new_status: Status
  created_at: string
  source: 'SYSTEM' | 'CUSTOMER' | 'ADMIN'
  actor_user_id: string | null
  actor_name?: string | null
  actor_telegram_id?: number | null
  actor_telegram_name?: string | null
  comment: string | null
}
