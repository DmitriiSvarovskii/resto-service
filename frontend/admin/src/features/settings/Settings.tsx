import { useState } from 'react'
import { useDraft } from '@/hooks/useDraft'
import { ApiError } from '@/api/http'
import { Button, Input } from '@/components/ui'
import { State } from '@/components/State'
import { useRestaurant, useUpdateRestaurant } from '@/hooks/useRestaurant'
import { exclusive } from '@/utils'
import { Timezone } from './Timezone'
import { Location } from './Location'
import { draftValues, legacyDuration, changes, fields, forms, type Block, type Restaurant } from './model'
import { Controls, Message, type Notice } from './Controls'

const cards = {
  info: {
    title: 'Информация о ресторане',
    help: 'Телефон укажите в международном формате.',
    labels: { name: 'Название ресторана', address: 'Адрес', phone: 'Контактный телефон',
      description: 'Описание' },
  },
  delivery: {
    title: 'Доставка',
    help: 'Доставка добавляется к стоимости блюд. Минимум проверяется до добавления доставки и только для заказов на доставку.',
    labels: { delivery_fee: 'Стоимость доставки, ₽', minimum_delivery_order_amount: 'Минимальная сумма заказа, ₽' },
  },
  cancellation: {
    title: 'Время на отмену заказа клиентом',
    help: 'Настройка определяет время, в течение которого клиент может самостоятельно отменить заказ при допустимом статусе. Срок фиксируется при создании заказа. Изменения действуют только для новых заказов.',
    labels: { minutes: 'Время на отмену, мин' },
  },
  cart: {
    title: 'Ограничения корзины',
    help: 'Три одинаковых блюда с одинаковыми модификаторами занимают одну позицию и составляют три единицы товара. Корзины не очищаются.',
    labels: { max_cart_items: 'Максимальное количество позиций', max_cart_units: 'Максимальное количество единиц товара' },
  },
}
type Draft = { original: Restaurant; values: Record<string, string> }

function Card({ block, restaurant, draft, change }: {
  block: Block; restaurant: Restaurant; draft?: Draft; change: (draft?: Draft) => void
}) {
  const { pending, save } = useUpdateRestaurant()
  const [guard] = useState(exclusive)
  const [saving, setSaving] = useState(false)
  const [notice, notify] = useState<Notice>()
  const [errors, show] = useState<Record<string, string>>({})
  const { title, labels, help } = cards[block]
  const original = draft?.original ?? restaurant
  const before = fields(block, original)
  const values = draft?.values ?? before

  function update(edited: Record<string, string>) {
    const next = draftValues(before, values, edited)
    change(next ? { original, values: next } : undefined)
    show({})
    notify(undefined)
  }
  function submit() {
    return guard(async () => {
      if (!draft || pending) return
      const result = forms[block].safeParse(values)
      if (!result.success) {
        show(Object.fromEntries(result.error.issues.map(issue => [String(issue.path[0]), issue.message])))
        return
      }
      const base = forms[block].safeParse(before)
      const source = block === 'info' ? { ...original } : { ...original.settings }
      const body = changes(base.success ? base.data : source, result.data)
      if (!Object.keys(body).length) { change(); return }
      setSaving(true)
      notify(undefined)
      try {
        await save({ block, body, before: source })
        change()
        notify({ text: 'Изменения сохранены' })
      } catch (error) {
        if (error instanceof ApiError && error.code === 'INVALID_COORDINATES') {
          show({ latitude: error.message })
        }
        const phone = error instanceof ApiError && error.status === 422 && 'phone' in body
        if (phone && Object.keys(body).length === 1) show({ phone: 'Проверьте номер телефона.' })
        notify({ error: true, text: phone ? 'Проверьте данные, включая международный номер телефона.' :
          error instanceof ApiError ? error.message : 'Не удалось сохранить изменения.' })
      } finally { setSaving(false) }
    })
  }
  return <section className={'panel settings-' + block}>
    <header className="panel-head"><h2>{title}</h2>
      {block === 'info' && <span className="badge primary">Валюта · {restaurant.currency}</span>}
    </header>
    <form className="settings-body" noValidate onSubmit={event => { event.preventDefault(); void submit() }}>
      <p>{help}</p>
      {block === 'cancellation' && legacyDuration(restaurant.settings.cancellation_timeout_seconds) &&
        <p className="notice warning">{legacyDuration(restaurant.settings.cancellation_timeout_seconds)}</p>}
      <div className="settings-fields">
        {Object.entries(labels).map(([key, label]) => {
          const props = {
            value: values[key], disabled: saving, 'aria-invalid': !!errors[key],
            'aria-describedby': errors[key] ? key + '-error' : undefined,
            onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => update({ [key]: event.target.value }),
          }
          return <label key={key}>{label}
            {key === 'description' ? <textarea className="field" {...props} /> :
              <Input inputMode={block !== 'info' ? 'numeric' : key === 'phone' ? 'tel' : 'text'}
                {...(block === 'cancellation' ? { type: 'number', min: 0, max: 35791394, step: 1 } : {})} {...props} />}
            {errors[key] && <small id={key + '-error'} role="alert">{errors[key]}</small>}
          </label>
        })}
      </div>
      {block === 'info' && <Timezone value={values.timezone} disabled={saving}
        change={timezone => update({ timezone })} />}
      {block === 'info' && <Location latitude={values.latitude} longitude={values.longitude}
        disabled={saving} update={update} error={errors.latitude || errors.longitude} />}
      <Message notice={notice} />
      <div className="line">
        <Button type="button" className="outline-btn" disabled={!draft || saving}
          onClick={() => { change(); show({}); notify(undefined) }}>Сбросить</Button>
        <Button disabled={!draft || pending}>{saving ? 'Сохранение…' : 'Сохранить'}</Button>
      </div>
    </form>
  </section>
}

export function RestaurantSettings() {
  const { data, error, refetch } = useRestaurant()
  const [drafts, setDrafts] = useState<Partial<Record<Block, Draft>>>({})
  const dirty = Object.values(drafts).some(Boolean)
  useDraft(dirty)

  if (!data) return <State error={error} retry={refetch} />
  const card = (block: Block) => <Card block={block} restaurant={data} draft={drafts[block]}
    change={draft => setDrafts(previous => ({ ...previous, [block]: draft }))} />
  return <div className="settings-grid">
    {error && <button className="link" role="alert" onClick={() => refetch()}>Не удалось обновить настройки. Повторить</button>}
    {card('info')}
    <Controls restaurant={data} />
    {card('delivery')}
    {card('cancellation')}
    {card('cart')}
  </div>
}
