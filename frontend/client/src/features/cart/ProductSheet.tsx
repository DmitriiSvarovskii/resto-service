import { currentLanguage, tr, num } from '../../i18n'
import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { read, RequestError } from '../../api/client'
import { BottomSheet, Button, Notice } from '../../components/ui'
import { ProductImage } from '../../components/ProductImage'
import { offer, rupees, type Product } from '../catalog/model'
import { preview, select, type Group, type Line } from './model'
import { useBasket } from './useCart'
import { Feedback, Stepper } from './Cart'

function Options({ group, ids, update }: { group: Group; ids: string[]; update: (ids: string[]) => void }) {
  const { min_selections: min, max_selections: max, modifiers } = group
  const single = max === 1
  const count = modifiers.filter(m => ids.includes(m.id)).length
  const hint = !min ? single ? tr('common.optional') : tr('dish.upTo', { max: num(max) })
    : single ? tr('dish.one') : tr('dish.range', { min: num(min), max: num(max) })
  if (!min && !modifiers.length) return null
  return <fieldset>
    <legend>{group.name}</legend>
    <p className={count < min ? 'warning' : 'hint'}>{hint}</p>
    {single && !min && <label>
      <input type="radio" name={group.id} checked={!count} onChange={() => update(select(group, ids, ''))} />
      {tr('dish.none')}
    </label>}
    {modifiers.map(m => {
      const checked = ids.includes(m.id)
      return <label key={m.id}>
        <input type={single ? 'radio' : 'checkbox'} name={group.id} checked={checked}
          disabled={!m.is_available || (!checked && select(group, ids, m.id) === ids)}
          onChange={() => update(select(group, ids, m.id))} />
        {m.name}
        {!m.is_available ? <small>{tr('dish.unavailable')}</small>
          : BigInt(m.price_delta) > 0n && <small>+{rupees(m.price_delta)}</small>}
      </label>
    })}
  </fieldset>
}

interface Props { edit?: Line; close: () => void }

export function ProductSheet({ id, edit, close }: Props & { id: string }) {
  const language = currentLanguage()
  const [picked, update] = useState<string[]>()
  const [quantity, set] = useState(edit?.quantity ?? 1)
  const submitted = useRef(false)
  const cart = useBasket()
  const result = useQuery({
    queryKey: ['product', id, language], queryFn: ({ signal }) => read<Product>('/products/' + id, signal, language),
    staleTime: 0, gcTime: 0, refetchOnWindowFocus: true, refetchOnReconnect: true,
  })
  const missing = result.error instanceof RequestError && result.error.status === 404
  if (!result.data || result.error) return <BottomSheet title={tr('dish.title')} close={close}>
    <Notice retry={result.error && !missing ? () => result.refetch() : undefined}>
      {missing ? tr('dish.gone') : result.error ? tr('dish.failed') : tr('dish.loading')}
    </Notice>
  </BottomSheet>
  const product = result.data
  const available = product.modifier_groups.flatMap(g => g.modifiers.filter(m => m.is_available).map(m => m.id))
  const original = edit?.selected_modifiers.map(m => m.id) ?? []
  const ids = picked ?? original.filter(id => available.includes(id))
  const { valid, total } = preview(product, ids, quantity)
  const impossible = !offer(product)
  const saving = !!edit && cart.busy?.(edit)
  const stale = !saving && edit && cart.data && !cart.data.items.some(row =>
    row.id === edit.id && row.quantity === edit.quantity && row.selected_modifiers.length === original.length &&
    row.selected_modifiers.every(modifier => original.includes(modifier.id)))
  function submit() {
    if (submitted.current) return
    submitted.current = true
    if (!edit) {
      void cart.write({ product, add: product.id, quantity, ids })
      close()
      return
    }
    void cart.write({ edit: edit.id, quantity, ids }).then(success => {
      submitted.current = false
      if (success) close()
    })
  }
  return <BottomSheet detail title={product.name} close={close} footer={<div className="purchase">
    <Feedback required />
    <div className="split"><span>{product.name}</span><strong>{rupees(total)}</strong></div>
    <div className="split">
      <Stepper value={quantity} fixed change={delta => set(n => Math.max(1, Math.min(1000, n + delta)))} />
      <Button disabled={result.isFetching || !valid || !!cart.status || stale || saving} onClick={submit}>
        {saving ? tr('common.saving') : edit ? tr('common.save') : tr('dish.add')}
      </Button>
    </div>
  </div>}>
    <div className="photo hero"><ProductImage product={product} eager /></div>
    <div className="description">
      <h2>{product.name}</h2>
      {product.weight != null && <small>{tr('menu.weight', { weight: num(product.weight) })}</small>}
      {product.description && <p>{product.description}</p>}
      {impossible && <p className="warning">{tr('dish.missing')}</p>}
      {stale && <p className="warning">{tr('dish.stale')}</p>}
      {original.some(id => !available.includes(id)) &&
        <p className="warning">{tr('dish.removed')}</p>}
      {ids.length >= 256 && <p className="warning">{tr('dish.limit')}</p>}
    </div>
    {product.modifier_groups.map(group => <Options key={group.id} group={group} ids={ids} update={update} />)}
  </BottomSheet>
}

