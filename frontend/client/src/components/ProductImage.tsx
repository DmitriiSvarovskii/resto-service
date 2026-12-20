import { useState } from 'react'
import { Utensils } from 'lucide-react'

export function ProductImage({ product, eager }: { product: { image_url: string | null }; eager: boolean }) {
  const [failed, fail] = useState(false)
  const src = product.image_url
  if (failed || !src || !/^https?:\/\//i.test(src)) return <Utensils aria-hidden size={32} />
  return <img alt="" src={src} width={400} height={400} decoding="async" referrerPolicy="no-referrer"
    loading={eager ? 'eager' : 'lazy'} onError={() => fail(true)} />
}
