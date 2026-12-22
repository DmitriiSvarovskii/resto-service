import { TranslationFields, useContent } from '@/features/content/Translations'
import { languageKey } from '@/features/content/model'
import { tr, renderMessage } from '@/i18n'
import { ApiError } from '@/api/http'
import { discard, useDraft } from '@/hooks/useDraft'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Button, Input, Modal, Switch } from '@/components/ui'
import { write } from '@/features/auth/session'
import { integer } from '@/features/catalog/model'
import { exclusive } from '@/utils'
import { initial, limits, refresh, request, schema, type Editor, type Values } from './model'

export function ModifierEditor({ editor, close, saved }: {
  editor: Editor; close: () => void; saved: () => void
}) {
  const group = editor.kind === 'groups'
  const title = group ? (editor.item ? tr('modifiers.editGroup') : tr('modifiers.addGroup'))
    : (editor.item ? tr('modifiers.editModifier') : tr('modifiers.addModifier'))
  const client = useQueryClient()
  const [guard] = useState(exclusive)
  const [busy, setBusy] = useState(false)
  const { register, watch, setValue, handleSubmit, setError, formState: { errors, isDirty } } =
    useForm<Values>({ defaultValues: initial(editor), resolver: zodResolver(schema) })
  const min = watch('min_selections')
  const max = watch('max_selections')

  const content = useContent(editor.item, watch('is_active'), group)
  const dirty = isDirty || content.dirty
  useDraft(dirty, busy)

  function dismiss() {
    if (!busy && discard(dirty)) close()
  }
  const submit = handleSubmit(async values => {
    const { method, path, body } = request(editor, values)
    content.apply(body)
    if (!Object.keys(body).length) { close(); return }
    if (editor.item?.is_active && !values.is_active && !window.confirm(group
      ? tr('modifiers.hideThisGroupOnAllLinked')
      : tr('modifiers.hideThisOptionOnAllLinked'))) return
    setBusy(true)
    try {
      await write(method, path, body, editor.item)
      if (group) {
        await Promise.all(['modifier-groups', 'assignments'].map(key =>
          client.invalidateQueries({ queryKey: [key] })))
      } else {
        await client.invalidateQueries({ queryKey: ['modifiers'] })
      }
      void client.invalidateQueries({ queryKey: ['analytics', 'live'] })
      saved()
    } catch (error) {
      if (error instanceof ApiError) content.serverError(error.code)
      if (error instanceof ApiError && (error.uncertain || error.code === 'EDIT_CONFLICT' || error.status === 404)) {
        void refresh(client)
      }
      const field = error instanceof ApiError && error.code === 'INVALID_SELECTION_LIMITS' ? 'max_selections' : 'root'
      setError(field, { message: error instanceof ApiError ? error.message : 'catalog.couldNotSaveChanges' })
    } finally { setBusy(false); void client.invalidateQueries({ queryKey: languageKey }) }
  })
  function field(key: 'min_selections' | 'max_selections' | 'sort_order' | 'price_delta', label: string) {
    return <label>{label}<Input inputMode="numeric" {...register(key)} />
      {errors[key] && <small role="alert">{renderMessage(errors[key]?.message)}</small>}</label>
  }
  function toggle(key: 'is_active' | 'is_available', label: string) {
    return <div className="line">{label}<Switch type="button" aria-label={label} checked={watch(key)}
      onCheckedChange={value => setValue(key, value, { shouldDirty: true })} /></div>
  }
  return <Modal title={title} close={dismiss}>
    <form onSubmit={event => { event.preventDefault(); void guard(async () => {
        if (!content.validate()) return
        setValue('name', content.base.name ?? '')
        setValue('description', content.base.description ?? '')
        await submit(event)
      }) }} noValidate>
      <fieldset className="catalog-form" disabled={busy}>
        {editor.kind === 'modifiers' && <h3>{tr('modifiers.group')} {editor.group.name}</h3>}
        {(editor.item || !group) && <p>{tr('modifiers.changesApplyToAllDishesWith')}</p>}
        <TranslationFields content={content} />
        {group ? <>
          <div className="grid grid-cols-2 gap-3">
            {field('min_selections', tr('modifiers.minimum'))}{field('max_selections', tr('modifiers.maximum'))}
          </div>
          {integer(min) && integer(max) && Number(min) <= Number(max) &&
            <p>{limits(Number(min), Number(max))}{tr('modifiers.aMinimumOf0MakesThe')}</p>}
        </> : field('price_delta', tr('modifiers.extraCharge'))}
        {field('sort_order', tr('catalog.displayOrder'))}
        {toggle('is_active', group ? tr('catalog.active') : tr('catalog.activeDish'))}
        {!group && toggle('is_available', tr('catalog.availableToOrder'))}
        {!group && <p>{tr('modifiers.ifAnActiveGroupHasFewer')}</p>}
        {errors.root && <div role="alert" className="notice danger">{renderMessage(errors.root.message)}</div>}
        <div className="line"><Button className="outline-btn" type="button" onClick={dismiss}>{tr('catalog.cancel')}</Button>
          <Button type="submit" disabled={!content.query.data || busy}>{busy ? tr('catalog.saving') : tr('catalog.save')}</Button></div>
      </fieldset>
    </form>
  </Modal>
}
