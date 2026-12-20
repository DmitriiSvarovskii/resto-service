import { ArrowLeft, Minus, Plus, Trash2 } from 'lucide-react'
import { Button, IconButton, BottomSheet } from '../../components/ui'
import { ProductImage } from '../../components/ProductImage'
import { rubles, type Product } from '../catalog/model'
import { issue, remaining, type Line } from './model'
import { useBasket } from './useCart'

export function Stepper({ value, change, fixed, disabled }: {
  value: number; change: (delta: number) => void; fixed?: boolean; disabled?: boolean
}) {
  return <div className="stepper">
    <IconButton label="Уменьшить" disabled={fixed && value === 1} onClick={() => change(-1)}><Minus size={19} /></IconButton>
    <span aria-live="polite">{value}</span>
    <IconButton label="Увеличить" disabled={disabled || value >= 1000} onClick={() => change(1)}><Plus size={19} /></IconButton>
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
    {text || 'Обновляем корзину…'}
    {retry ? <button onClick={retry}>Повторить</button>
      : message && (!status || (!signedIn && !required)) && <button onClick={() => notify('')}>Понятно</button>}
  </div>
}

function Row({ line, product, compact }: { line: Line; product?: Product; compact?: boolean }) {
  const cart = useBasket()
  const editable = !compact && (!product || product.modifier_groups.length || line.selected_modifiers.length || !line.is_available)
  const info = <>
    {!compact && <span className="photo thumb"><ProductImage product={line} eager={false} /></span>}
    <span>
      {!compact && <strong>{line.product_name}</strong>}
      {!compact && product?.weight != null && <small>{product.weight} г</small>}
      {line.selected_modifiers.map(m => <small key={m.id}>{m.name}
        {BigInt(m.price_delta) > 0n && ' +' + rubles(m.price_delta)}</small>)}
      {compact && !line.selected_modifiers.length && 'Без добавок'}
      {!!editable && <small className="change">Изменить</small>}
    </span>
  </>
  return <li className={line.is_available ? 'position' : 'position invalid'}>
    <div className="row-head">
      {editable ? <button disabled={!!cart.pending} onClick={() => cart.open({ product: line.product_id, edit: line })}>
        {info}
      </button> : <div>{info}</div>}
      <IconButton label={'Удалить · ' + line.product_name} disabled={!!cart.pending}
        onClick={() => cart.write({ remove: line.id })}><Trash2 size={18} /></IconButton>
    </div>
    {!line.is_available && <p className="warning">{line.issues.map(issue).join(' ') || 'Позиция недоступна.'} Не входит в сумму.</p>}
    {line.previous_unit_total !== null && <p className="warning">
      Цена за штуку изменилась с {rubles(line.previous_unit_total)} до {rubles(line.unit_total)}
    </p>}
    <div className="split"><LineStepper line={line} /><strong>{rubles(line.item_total)}</strong></div>
  </li>
}

export function CartDialog({ close }: { close: () => void }) {
  const { panel, data, write, open, pending } = useBasket()
  if (!panel || 'product' in panel) return null
  if ('clear' in panel) return <BottomSheet title="Очистить корзину?" close={close}>
    <Feedback />
    <div className="split"><button onClick={close}>Отмена</button>
      <Button disabled={!!pending} onClick={async () => { if (await write({ clear: true })) close() }}>Очистить</Button>
    </div>
  </BottomSheet>
  const lines = data?.items.filter(row => row.product_id === panel.variants) ?? []
  return <BottomSheet title={lines[0]?.product_name ?? 'Варианты'} close={close}
    footer={<Button onClick={() => open({ product: panel.variants })}>Добавить другой вариант</Button>}>
    <Feedback />
    {!lines.length && <p className="hint">В корзине нет этого блюда.</p>}
    <ul>{lines.map(line => <Row key={line.id} line={line} compact />)}</ul>
  </BottomSheet>
}

interface Delivery { delivery_fee: string; minimum_delivery_order_amount: string }

function Gap({ delivery }: { delivery?: Delivery }) {
  const { data } = useBasket()
  const gap = remaining(data?.subtotal ?? '0', delivery?.minimum_delivery_order_amount)
  return gap > 0n ? <p className="hint">До минимальной суммы ещё {rubles(gap)}</p> : null
}

export function CartBar({ go, delivery }: { go: () => void; delivery?: Delivery }) {
  const { data } = useBasket()
  if (!data?.items.length) return null
  return <footer className="dock">
    <Gap delivery={delivery} />
    <Button onClick={go}><span>Корзина · {data.total_units}</span><span>{rubles(data.subtotal)}</span></Button>
  </footer>
}

export function CartScreen({ back, products, delivery, modeKnown, reason, checkout }: {
  reason: string; checkout: () => void
  back: () => void; products: Map<string, Product>; delivery?: Delivery; modeKnown: boolean
}) {
  const { data, open, pending, status, fetching } = useBasket()
  return <main className="basket pad">
    <header className="split">
      <IconButton label="Назад" onClick={back}><ArrowLeft /></IconButton>
      <h2>Корзина</h2>
      {!!data?.items.length && <button disabled={!!pending} onClick={() => open({ clear: true })}>Очистить</button>}
    </header>
    <Feedback required />
    {data?.items.length ? <>
      <ul>{data.items.map(line => <Row key={line.id} line={line} product={products.get(line.product_id)} />)}</ul>
      <div className="totals">
        {reason && <p className="warning">{reason}</p>}
        <div className="split">Блюда <span>{rubles(data.subtotal)}</span></div>
        {delivery && <div className="split">Доставка <span>{rubles(delivery.delivery_fee)}</span></div>}
        {modeKnown ? <strong className="split">Предварительно
          <span>{rubles(BigInt(data.subtotal) + BigInt(delivery?.delivery_fee ?? '0'))}</span>
        </strong> : <p>Способ получения недоступен. Вернитесь в меню.</p>}
      </div>
      <Button disabled={!!(reason || status || pending || fetching)} onClick={checkout}>Оформить заказ</Button>
    </> : !status && <div className="notice">В корзине пока пусто.<br /><Button onClick={back}>К меню</Button></div>}
  </main>
}
