import { useQueryClient } from '@tanstack/react-query'
import type { Account } from '../auth/Access'
import type { Mode, Restaurant } from '../restaurant/Restaurant'
import { AreaSelect, usePreview, type AreaChoice } from '../checkout/DeliveryArea'
import { consistent, explain } from '../checkout/model'
import { tr, num } from '../../i18n'
import { LanguageSwitch } from '../../i18n/Language'
import { ArrowLeft, Minus, Plus, Trash2 } from 'lucide-react'
import { Button, IconButton, BottomSheet } from '../../components/ui'
import { ProductImage } from '../../components/ProductImage'
import { rupees, type Product } from '../catalog/model'
import { issue, remaining, type Line } from './model'
import { useBasket } from './useCart'

export function Stepper({ value, change, fixed, disabled }: {
  value: number; change: (delta: number) => void; fixed?: boolean; disabled?: boolean
}) {
  return <div className="stepper">
    <IconButton label={tr('cart.less')} disabled={fixed && value === 1} onClick={() => change(-1)}><Minus size={19} /></IconButton>
    <span aria-live="polite">{num(value)}</span>
    <IconButton label={tr('cart.more')} disabled={disabled || value >= 1000} onClick={() => change(1)}><Plus size={19} /></IconButton>
  </div>
}

export function LineStepper({ line }: { line: Line }) {
  const { write } = useBasket()
  return <Stepper value={line.quantity} disabled={!line.is_available} change={delta => write({ line, delta })} />
}

export function Feedback({ required = false }: { required?: boolean }) {
  const { status, message, retry, pending, notify, signedIn } = useBasket()
  const text = (required && status) || message
  if (!text && !pending) return null
  return <div className="feedback" role="status" data-pending={!!pending && !text}>
    {text || tr('cart.updating')}
    {retry ? <button onClick={retry}>{tr('common.retry')}</button>
      : message && (!status || (!signedIn && !required)) && <button onClick={() => notify('')}>{tr('common.ok')}</button>}
  </div>
}

function Row({ line, product, compact }: { line: Line; product?: Product; compact?: boolean }) {
  const cart = useBasket()
  const editable = !compact && (!product || product.modifier_groups.length || line.selected_modifiers.length || !line.is_available)
  const info = <>
    {!compact && <span className="photo thumb"><ProductImage product={line} size={256} eager={false} /></span>}
    <span>
      {!compact && <strong>{line.product_name}</strong>}
      {!compact && product?.weight != null && <small>{tr('menu.weight', { weight: num(product.weight) })}</small>}
      {line.selected_modifiers.map(m => <small key={m.id}>{m.name}
        {BigInt(m.price_delta) > 0n && ' +' + rupees(m.price_delta)}</small>)}
      {compact && !line.selected_modifiers.length && tr('cart.noExtras')}
      {!!editable && <small className="change">{tr('common.edit')}</small>}
    </span>
  </>
  return <li className={line.is_available ? 'position' : 'position invalid'}>
    <div className="row-head">
      {editable ? <button disabled={cart.busy?.(line)} onClick={() => cart.open({ product: line.product_id, edit: line })}>
        {info}
      </button> : <div>{info}</div>}
      <IconButton label={tr('cart.remove', { name: line.product_name })} onClick={() => cart.write({ remove: line })}><Trash2 size={18} /></IconButton>
    </div>
    {!line.is_available && <p className="warning">{tr('cart.excluded', { reason: line.issues.map(issue).join(' ') || tr('cart.invalid') })}</p>}
    {line.previous_unit_total !== null && <p className="warning">
      {tr('cart.price', { old: rupees(line.previous_unit_total), price: rupees(line.unit_total) })}
    </p>}
    <div className="split"><LineStepper line={line} /><strong>{cart.busy?.(line) ? '…' : rupees(line.item_total)}</strong></div>
  </li>
}

export function CartDialog({ close }: { close: () => void }) {
  const { panel, data, write, open, pending } = useBasket()
  if (!panel || 'product' in panel) return null
  if ('clear' in panel) return <BottomSheet title={tr('cart.confirm')} close={close}>
    <Feedback />
    <div className="split"><button onClick={close}>{tr('common.cancel')}</button>
      <Button disabled={!!pending} onClick={async () => { if (await write({ clear: true })) close() }}>{tr('cart.clear')}</Button>
    </div>
  </BottomSheet>
  const lines = data?.items.filter(row => row.product_id === panel.variants) ?? []
  return <BottomSheet title={lines[0]?.product_name ?? tr('cart.variants')} close={close}
    footer={<Button onClick={() => open({ product: panel.variants })}>{tr('cart.another')}</Button>}>
    <Feedback />
    {!lines.length && <p className="hint">{data ? tr('cart.absent') : tr('cart.loading')}</p>}
    <ul>{lines.map(line => <Row key={line.id} line={line} compact />)}</ul>
  </BottomSheet>
}

interface Delivery { delivery_fee: string; minimum_delivery_order_amount: string }

function Gap({ delivery }: { delivery?: Delivery }) {
  const { data } = useBasket()
  const gap = remaining(data?.subtotal ?? '0', delivery?.minimum_delivery_order_amount)
  return gap > 0n ? <p className="hint">{tr('cart.gap', { amount: rupees(gap) })}</p> : null
}

export function CartBar({ go, delivery }: { go: () => void; delivery?: Delivery }) {
  const { data, pending } = useBasket()
  if (!data?.items.length) return null
  return <footer className="dock">
    {!pending && <Gap delivery={delivery} />}
    <Button onClick={go}><span>{tr('cart.count', { units: num(data.total_units) })}</span><span>{pending ? '…' : rupees(data.subtotal)}</span></Button>
  </footer>
}

export function CartScreen({ availabilityBlocked, back, products, delivery, modeKnown, reason, checkout, area, mode, user, place }: {
  area?: AreaChoice; mode: Mode; user?: Account; place?: Restaurant
  availabilityBlocked?: boolean; reason: string; checkout: () => void
  back: () => void; products: Map<string, Product>; delivery?: Delivery; modeKnown: boolean
}) {
  const { data, open, pending, status, fetching } = useBasket()
  const cache = useQueryClient()
  const preview = usePreview(user, mode, place, area, modeKnown && !availabilityBlocked && !pending && !fetching && !status)
  const quote = !pending && data && preview.data && !preview.error && consistent(data, preview.data, mode)
    ? preview.data : undefined
  const missing = area && !area.selected
  const problem = pending ? '' : reason || (missing ? tr('area.choose') : preview.error ? explain(preview.error)
    : quote?.issues.map(issue).join(' '))
  return <main className="basket pad">
    <header className="split">
      <IconButton label={tr('common.back')} onClick={back}><ArrowLeft /></IconButton>
      <h2>{tr('cart.title')}</h2><LanguageSwitch />
      {!!data?.items.length && <button disabled={!!pending} onClick={() => open({ clear: true })}>{tr('cart.clear')}</button>}
    </header>
    <Feedback required />
    {data?.items.length ? <>
      <ul>{data.items.map(line => <Row key={line.id} line={line} product={products.get(line.product_id)} />)}</ul>
      <div className="totals">
        {area && <AreaSelect choice={area} />}
        {problem && <p className="warning">{problem}</p>}
        {preview.isFetching && <p className="hint">{tr('checkout.calculating')}</p>}
        {!missing && modeKnown && !availabilityBlocked && !fetching && !preview.isFetching && !quote && !pending && <button onClick={() => {
          void cache.invalidateQueries({ queryKey: ['restaurant'] })
          void preview.refetch()
        }}>{tr('checkout.reload', { reason: tr('checkout.check') })}</button>}
        <div className="split">{tr('common.food')} <span>{pending ? '…' : rupees(data.subtotal)}</span></div>
        {delivery && quote && <div className="split">{tr('common.delivery')} <span>{rupees(quote.delivery_fee)}</span></div>}
        {modeKnown && quote && <strong className="split">{tr('cart.estimate')}
          <span>{rupees(quote.total)}</span>
        </strong>}
        {!modeKnown && <p>{tr('cart.method')}</p>}
      </div>
      <Button disabled={!!(problem || status || pending || fetching || preview.isFetching || !modeKnown || !quote?.can_checkout)} onClick={checkout}>{tr('cart.checkout')}</Button>
    </> : !status && <div className="notice">{tr('cart.empty')}<br /><Button onClick={back}>{tr('cart.menu')}</Button></div>}
  </main>
}
