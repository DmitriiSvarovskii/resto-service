import { TranslationFields, useContent } from '@/features/content/Translations'
import { Languages, type LanguageDraft } from '@/features/content/Languages'
import { languageKey } from '@/features/content/model'
import { useQueryClient } from '@tanstack/react-query'
import { tr, renderMessage, type Key } from '@/i18n'
import { useState } from 'react'
import { useDraft } from '@/hooks/useDraft'
import { ApiError } from '@/api/http'
import { Button, Input } from '@/components/ui'
import { State } from '@/components/State'
import { useRestaurant, useUpdateRestaurant } from '@/hooks/useRestaurant'
import { exclusive } from '@/utils'
import { Delivery, areaDrafts, validArea, type AreaDraft } from './Delivery'
import { Hours } from './Hours'
import { Timezone } from './Timezone'
import { Location } from './Location'
import { draftValues, legacyDuration, changes, fields, forms, type Block, type Restaurant } from './model'
import { Controls, Message, type Notice } from './Controls'

const cards = {
  hours: { title: 'hours.title', help: 'hours.help', labels: {} },
  info: {
    title: 'settings.restaurantInformation',
    help: 'settings.phoneHint',
    labels: { address: 'settings.address', phone: 'settings.contactNumber' },
  },
  delivery: {
    title: 'area.settings',
    help: 'settings.deliveryIsAddedToTheCost',
    labels: { delivery_fee: 'settings.deliveryFee', minimum_delivery_order_amount: 'settings.minimumOrderAmount',
      average_delivery_time_minutes: 'hours.estimate' },
  },
  cancellation: {
    title: 'settings.customerCancellationWindow',
    help: 'settings.customersCanCancelWithinThisWindow',
    labels: { minutes: 'settings.cancellationWindowMin' },
  },
  cart: {
    title: 'settings.cartLimits',
    help: 'settings.threeIdenticalDishesWithTheSame',
    labels: { max_cart_items: 'settings.maximumCartLines', max_cart_units: 'settings.maximumUnits' },
  },
} as const
type Draft = { original: Restaurant; values: Record<string, string>; areas?: AreaDraft[] }

function Card({ block, restaurant, draft, change, content }: {
  content?: ReturnType<typeof useContent>
  block: Block; restaurant: Restaurant; draft?: Draft; change: (draft?: Draft) => void
}) {
  const client = useQueryClient()
  const { pending, save } = useUpdateRestaurant()
  const [guard] = useState(exclusive)
  const [saving, setSaving] = useState(false)
  const [notice, notify] = useState<Notice>()
  const [errors, show] = useState<Record<string, string>>({})
  const { title, labels, help } = cards[block]
  const original = draft?.original ?? restaurant
  const before = fields(block, original)
  const values = draft?.values ?? before
  const areas = draft?.areas ?? (block === 'delivery' ? areaDrafts(original.settings.delivery_areas) : [])

  function reset() {
    content?.reset()
    change()
    show({})
    notify(undefined)
  }
  function update(edited: Record<string, string>) {
    const next = draftValues(before, values, edited)
    change(next || content?.dirty || draft?.areas ? { original, values: next ?? before, areas: draft?.areas } : undefined)
    show({})
    notify(undefined)
  }
  function submit() {
    return guard(async () => {
      if (!draft || pending) return
      if (content && !content.validate()) return
      if (block === 'delivery') {
        if (values.delivery_pricing_mode === 'AREA' && !areas.some(row => row.is_active)) {
          notify({ error: true, text: 'errors.ACTIVE_AREA_REQUIRED' })
          return
        }
        if (values.delivery_pricing_mode === 'AREA' && !areas.every(validArea)) {
          notify({ error: true, text: 'area.invalid' })
          return
        }
      }
      const formValues = block === 'delivery' && values.delivery_pricing_mode === 'AREA'
        ? { ...values, delivery_fee: before.delivery_fee } : values
      const result = forms[block].safeParse(content ? { ...values, name: content.base.name ?? '',
        description: content.base.description ?? '' } : formValues)
      if (!result.success) {
        show(Object.fromEntries(result.error.issues.map(issue => [String(issue.path[0]), issue.message])))
        return
      }
      const base = forms[block].safeParse(before)
      const source = block === 'info' ? { ...original } : { ...original.settings }
      const body = changes(base.success ? base.data : source, result.data)
      if (draft.areas && values.delivery_pricing_mode === 'AREA') body.delivery_areas = areas.map(row => ({
        ...row, name_ru: row.name_ru.trim(), name_en: row.name_en.trim(),
        fee: BigInt(row.fee).toString(), sort_order: Number(row.sort_order),
      }))
      content?.apply(body)
      if (!Object.keys(body).length) { reset(); return }
      setSaving(true)
      notify(undefined)
      try {
        await save({ block, body, before: source })
        reset()
        notify({ text: 'settings.changesSaved' })
      } catch (error) {
        if (error instanceof ApiError) content?.serverError(error.code)
        if (error instanceof ApiError && error.code === 'INVALID_COORDINATES') {
          show({ latitude: error.message })
        }
        notify({ error: true, text: error instanceof ApiError ? error.message : 'catalog.couldNotSaveChanges' })
      } finally {
        setSaving(false)
        if (content) void client.invalidateQueries({ queryKey: languageKey })
      }
    })
  }
  return <section className={'panel settings-' + block}>
    <header className="panel-head"><h2>{tr(title)}</h2>
      {block === 'info' && <span className="badge primary">{tr('settings.currency')} {restaurant.currency}</span>}
    </header>
    <form className="settings-body" noValidate onSubmit={event => { event.preventDefault(); void submit() }}>
      <p>{tr(help)}</p>
      {block === 'cancellation' && legacyDuration(restaurant.settings.cancellation_timeout_seconds) &&
        <p className="notice warning">{legacyDuration(restaurant.settings.cancellation_timeout_seconds)}</p>}
      {content && <fieldset disabled={saving} className="min-w-0">
        <TranslationFields content={{ ...content, update: (key, value) => {
          const dirty = content.update(key, value)
          change(dirty || draftValues(before, values, {}) ? { original, values } : undefined)
          notify(undefined)
          return dirty
        } }} />
      </fieldset>}
      {block === 'delivery' && <Delivery values={values} update={update} areas={areas} disabled={saving}
        change={rows => {
          change({ original, values, areas: rows })
          notify(undefined)
        }} />}
      {block === 'hours' && <Hours values={values} update={update} errors={errors}
        disabled={saving} zone={restaurant.timezone} />}
      {block !== 'hours' && <div className="settings-fields">
        {Object.entries(labels).map(([key, label]) => {
          if (key === 'delivery_fee' && values.delivery_pricing_mode === 'AREA') return null
          const props = {
            value: values[key], disabled: saving, 'aria-invalid': !!errors[key],
            'aria-describedby': errors[key] ? key + '-error' : undefined,
            onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => update({ [key]: event.target.value }),
          }
          return <label key={key}>{tr(label as Key)}
            <Input inputMode={block !== 'info' ? 'numeric' : key === 'phone' ? 'tel' : 'text'}
                {...(block === 'cancellation' ? { type: 'number', min: 0, max: 35791394, step: 1 } : {})} {...props} />
            {errors[key] && <small id={key + '-error'} role="alert">{renderMessage(errors[key])}</small>}
          </label>
        })}
      </div>}
      {block === 'info' && <Timezone value={values.timezone} disabled={saving}
        change={timezone => update({ timezone })} />}
      {block === 'info' && <Location latitude={values.latitude} longitude={values.longitude}
        disabled={saving} update={update} error={errors.latitude || errors.longitude} />}
      <Message notice={notice} />
      <div className="line">
        <Button type="button" className="outline-btn" disabled={!draft || saving}
          onClick={reset}>{tr('catalog.reset')}</Button>
        <Button disabled={!draft || pending || saving || (content && !content.query.data)}>{saving ? tr('catalog.saving') : tr('catalog.save')}</Button>
      </div>
    </form>
  </section>
}

export function DeliverySettings() {
  const { data, error, refetch } = useRestaurant()
  const [draft, setDraft] = useState<Draft>()
  useDraft(!!draft)
  if (!data) return <State error={error} retry={refetch} />
  return <>
    {error && <button className="link" role="alert" onClick={() => refetch()}>{tr('settings.couldNotRefreshSettingsRetry')}</button>}
    <Card block="delivery" restaurant={data} draft={draft} change={setDraft} />
  </>
}

export function RestaurantSettings() {
  const { data, error, refetch } = useRestaurant()
  const [drafts, setDrafts] = useState<Partial<Record<Block, Draft>>>({})
  const [languageDraft, setLanguageDraft] = useState<LanguageDraft>()
  const [busy, pending] = useState(false)
  const info = drafts.info?.original ?? data
  const content = useContent(info, !!info?.is_active)
  const dirty = Object.values(drafts).some(Boolean) || !!languageDraft
  useDraft(dirty, busy)

  if (!data) return <State error={error} retry={refetch} />
  const card = (block: Exclude<Block, 'delivery'>) => <Card content={block === 'info' ? content : undefined} block={block} restaurant={data} draft={drafts[block]}
    change={draft => setDrafts(previous => ({ ...previous, [block]: draft }))} />
  return <div className="settings-grid">
    {error && <button className="link" role="alert" onClick={() => refetch()}>{tr('settings.couldNotRefreshSettingsRetry')}</button>}
    {card('info')}
    <Languages draft={languageDraft} change={setLanguageDraft} busy={busy} pending={pending} />
    <Controls restaurant={data} />
    {card('hours')}
    {card('cancellation')}
    {card('cart')}
  </div>
}
