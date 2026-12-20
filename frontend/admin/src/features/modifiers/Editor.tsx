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
  const title = group ? (editor.item ? 'Изменить группу' : 'Добавить группу')
    : (editor.item ? 'Изменить модификатор' : 'Добавить модификатор')
  const client = useQueryClient()
  const [guard] = useState(exclusive)
  const [busy, setBusy] = useState(false)
  const { register, watch, setValue, handleSubmit, setError, formState: { errors, isDirty } } =
    useForm<Values>({ defaultValues: initial(editor), resolver: zodResolver(schema) })
  const min = watch('min_selections')
  const max = watch('max_selections')

  useDraft(isDirty, busy)

  function dismiss() {
    if (!busy && discard(isDirty)) close()
  }
  const submit = handleSubmit(async values => {
    const { method, path, body } = request(editor, values)
    if (!Object.keys(body).length) { close(); return }
    if (editor.item?.is_active && !values.is_active && !window.confirm(group
      ? 'Скрыть группу у всех связанных блюд? Выбор в ней больше не потребуется. Связи сохранятся.'
      : 'Скрыть вариант у всех связанных блюд? Если доступных вариантов станет меньше минимума, блюда нельзя будет заказать.')) return
    setBusy(true)
    try {
      await write(method, path, body, editor.item)
      await refresh(client)
      saved()
    } catch (error) {
      if (error instanceof ApiError && (error.uncertain || error.code === 'EDIT_CONFLICT' || error.status === 404)) {
        void refresh(client)
      }
      const field = error instanceof ApiError && error.code === 'INVALID_SELECTION_LIMITS' ? 'max_selections' : 'root'
      setError(field, { message: error instanceof ApiError ? error.message : 'Не удалось сохранить изменения.' })
    } finally { setBusy(false) }
  })
  function field(key: 'name' | 'min_selections' | 'max_selections' | 'sort_order' | 'price_delta', label: string) {
    return <label>{label}<Input inputMode={key === 'name' ? 'text' : 'numeric'} {...register(key)} />
      {errors[key] && <small role="alert">{errors[key]?.message}</small>}</label>
  }
  function toggle(key: 'is_active' | 'is_available', label: string) {
    return <div className="line">{label}<Switch type="button" aria-label={label} checked={watch(key)}
      onCheckedChange={value => setValue(key, value, { shouldDirty: true })} /></div>
  }
  return <Modal title={title} close={dismiss}>
    <form onSubmit={event => { event.preventDefault(); void guard(() => submit(event)) }} noValidate>
      <fieldset className="catalog-form" disabled={busy}>
        {editor.kind === 'modifiers' && <h3>Группа · {editor.group.name}</h3>}
        {(editor.item || !group) && <p>Изменения применяются ко всем блюдам с этой группой.</p>}
        {field('name', 'Название')}
        {group ? <>
          <label>Описание<textarea className="field" {...register('description')} />
            {errors.description && <small role="alert">{errors.description.message}</small>}</label>
          <div className="grid grid-cols-2 gap-3">
            {field('min_selections', 'Минимум')}{field('max_selections', 'Максимум')}
          </div>
          {integer(min) && integer(max) && Number(min) <= Number(max) &&
            <p>{limits(Number(min), Number(max))}. Минимум 0 позволяет пропустить группу.</p>}
        </> : field('price_delta', 'Доплата, ₽')}
        {field('sort_order', 'Порядок отображения')}
        {toggle('is_active', group ? 'Активна' : 'Активно')}
        {!group && toggle('is_available', 'Доступно для заказа')}
        {!group && <p>Если в активной группе останется меньше доступных вариантов, чем требуется, блюдо нельзя будет заказать.</p>}
        {errors.root && <div role="alert" className="notice danger">{errors.root.message}</div>}
        <div className="line"><Button className="outline-btn" type="button" onClick={dismiss}>Отмена</Button>
          <Button type="submit" disabled={busy}>{busy ? 'Сохранение…' : 'Сохранить'}</Button></div>
      </fieldset>
    </form>
  </Modal>
}
