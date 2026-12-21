import { useState } from 'react'
import { Utensils } from 'lucide-react'

export function ProductImage({ product, eager }: { product: { image_url: string | null }; eager: boolean }) {
  const [failed, fail] = useState<string>()
  const src = product.image_url
  const local = src && /^\/media\/products\/[a-f0-9-]{36}\/[a-f0-9-]{36}\/[a-f0-9]{32}\.webp$/.test(src)
  if (failed === src || !src || !local && !/^https?:\/\//i.test(src)) return <Utensils aria-hidden size={32} />
  return <img alt="" src={src} width={400} height={400} decoding="async" referrerPolicy="no-referrer"
    loading={eager ? 'eager' : 'lazy'} onError={() => fail(src)} />
}
