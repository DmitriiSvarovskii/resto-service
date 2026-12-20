import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { read, RequestError } from '../../api/client'
import { BottomSheet, Button, Notice } from '../../components/ui'
import { ProductImage } from '../../components/ProductImage'
import { offer, rubles, type Product } from '../catalog/model'
import { preview, select, type Group, type Line } from './model'
import { useBasket } from './useCart'
import { Feedback, Stepper } from './Cart'

function Options({ group, ids, update }: { group: Group; ids: string[]; update: (ids: string[]) => void }) {
  const { min_selections: min, max_selections: max, modifiers } = group
  const single = max === 1
  const count = modifiers.filter(m => ids.includes(m.id)).length
  const hint = !min ? single ? 'По желанию' : 'По желанию · до ' + max
    : single ? 'Выберите 1 вариант' : 'Выберите от ' + min + ' до ' + max
  if (!min && !modifiers.length) return null
  return <fieldset>
    <legend>{group.name}</legend>
    <p className={count < min ? 'warning' : 'hint'}>{hint}</p>
    {single && !min && <label>
      <input type="radio" name={group.id} checked={!count} onChange={() => update(select(group, ids, ''))} />
      Без добавки
    </label>}
    {modifiers.map(m => {
      const checked = ids.includes(m.id)
      return <label key={m.id}>
        <input type={single ? 'radio' : 'checkbox'} name={group.id} checked={checked}
          disabled={!m.is_available || (!checked && select(group, ids, m.id) === ids)}
          onChange={() => update(select(group, ids, m.id))} />
        {m.name}
        {!m.is_available ? <small>Недоступно</small>
          : BigInt(m.price_delta) > 0n && <small>+{rubles(m.price_delta)}</small>}
      </label>
    })}
  </fieldset>
}

interface Props { edit?: Line; close: () => void }

function Dish({ product, edit, close }: Props & { product: Product }) {
  const cart = useBasket()
  const available = product.modifier_groups.flatMap(g => g.modifiers.filter(m => m.is_available).map(m => m.id))
  const original = edit?.selected_modifiers.map(m => m.id) ?? []
  const [ids, update] = useState(() => original.filter(id => available.includes(id)))
  const [quantity, set] = useState(edit?.quantity ?? 1)
  const [saving, wait] = useState(false)
  const { valid, total } = preview(product, ids, quantity)
  const impossible = !offer(product)
  const stale = edit && !cart.data?.items.some(row => row.id === edit.id && row.quantity === edit.quantity)
  async function submit() {
    wait(true)
    const success = await cart.write(edit ? { edit: edit.id, quantity, ids } : { add: product.id, quantity, ids })
    wait(false)
    if (success) close()
  }
  return <BottomSheet detail title={product.name} close={close} footer={<div className="purchase">
    <Feedback required />
    <div className="split"><span>{product.name}</span><strong>{rubles(total)}</strong></div>
    <div className="split">
      <Stepper value={quantity} fixed change={delta => set(n => Math.max(1, Math.min(1000, n + delta)))} />
      <Button disabled={!valid || !!cart.pending || !!cart.status || stale || saving} onClick={submit}>
        {saving ? 'Сохраняем…' : edit ? 'Сохранить' : 'Добавить'}
      </Button>
    </div>
  </div>}>
    <div className="photo hero"><ProductImage product={product} eager /></div>
    <div className="description">
      <h2>{product.name}</h2>
      {product.weight != null && <small>{product.weight} г</small>}
      {product.description && <p>{product.description}</p>}
      {impossible && <p className="warning">Блюдо или обязательные варианты сейчас недоступны.</p>}
      {stale && <p className="warning">Позиция изменилась. Откройте её заново.</p>}
      {original.some(id => !available.includes(id)) &&
        <p className="warning">Недоступные добавки сняты с выбора. Проверьте состав перед сохранением.</p>}
      {ids.length >= 256 && <p className="warning">Выбрано максимально возможное число добавок.</p>}
    </div>
    {product.modifier_groups.map(group => <Options key={group.id} group={group} ids={ids} update={update} />)}
  </BottomSheet>
}

export function ProductSheet({ id, edit, close }: Props & { id: string }) {
  const result = useQuery({
    queryKey: ['product', id], queryFn: ({ signal }) => read<Product>('/products/' + id, signal),
    staleTime: 0, gcTime: 0, refetchOnWindowFocus: false, refetchOnReconnect: false,
  })
  const missing = result.error instanceof RequestError && result.error.status === 404
  if (!result.data || result.error) return <BottomSheet title="Блюдо" close={close}>
    <Notice retry={result.error && !missing ? () => result.refetch() : undefined}>
      {missing ? 'Блюдо больше недоступно.' : result.error ? 'Не удалось загрузить блюдо.' : 'Загружаем блюдо…'}
    </Notice>
  </BottomSheet>
  return <Dish product={result.data} edit={edit} close={close} />
}
