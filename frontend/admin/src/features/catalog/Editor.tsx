import { ApiError } from '@/api/http'
import { discard, useDraft } from '@/hooks/useDraft'
import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { ImageOff } from 'lucide-react'
import { Button, Input, Modal, Switch } from '@/components/ui'

import { Assignments } from '@/features/modifiers/Assignments'
import { write } from '@/features/auth/session'
import { exclusive } from '@/utils'
import { initial, invalidate, photoUrl, request, schema, tree, type Category, type Editor, type Values } from './model'

export function Photo({ url }: { url: string | null }) {
  const [failed, setFailed] = useState('')
  return url && photoUrl(url) && url !== failed
    ? <img className="catalog-photo" alt="Фото" loading="lazy" referrerPolicy="no-referrer"
        src={url} onError={() => setFailed(url)} />
    : <span className="catalog-photo" title={url ? 'Изображение недоступно' : 'Нет фотографии'}><ImageOff /></span>
}

export function Options({ rows, exclude }: { rows: Category[]; exclude?: string }) {
  return tree(rows, undefined, exclude).map(({ row, depth }) =>
    <option key={row.id} value={row.id}>
      {'— '.repeat(Math.min(depth, 5))}{depth > 5 && '[' + (depth + 1) + '] '}{row.name}{!row.is_active && ' (неактивна)'}
    </option>)
}

function Preview({ url }: { url: string }) {
  const [preview, show] = useState(url)
  useEffect(() => {
    const timer = window.setTimeout(() => show(url), 450)
    return () => window.clearTimeout(timer)
  }, [url])
  return <Photo key={preview} url={preview === url ? preview : null} />
}

export function CatalogEditor({ editor, rows, close, saved }: {
  editor: Editor; rows: Category[]; close: () => void; saved: () => void
}) {
  const product = editor.kind === 'products'
  const title = editor.item ? (product ? 'Изменить блюдо' : 'Изменить категорию')
    : (product ? 'Добавить блюдо' : 'Добавить категорию')
  const client = useQueryClient()
  const [guard] = useState(exclusive)
  const [draft, change] = useState<string[]>()
  const [linkBusy, pending] = useState(false)
  const [busy, setBusy] = useState(false)
  const { register, watch, handleSubmit, setValue, setError, formState: { errors, isDirty } } =
    useForm<Values>({ defaultValues: initial(editor), resolver: zodResolver(schema(product)) })

  const dirty = isDirty || !!draft
  const saving = busy || linkBusy
  useDraft(dirty, saving)

  function dismiss() {
    if (!saving && discard(dirty)) close()
  }
  const submit = handleSubmit(async values => {
    if (linkBusy || draft) return
    if (values.category && !tree(rows, undefined, product ? undefined : editor.item?.id)
      .some(({ row }) => row.id === values.category)) {
      setError('category', { message: 'Категория больше недоступна. Выберите другую.' })
      return
    }
    const { method, path, body } = request(editor, values)
    if (!Object.keys(body).length) { close(); return }
    if (!product && editor.item?.is_active && !values.is_active &&
      !window.confirm('Деактивировать категорию? Вся ветка и её блюда исчезнут из клиентского каталога. Собственные настройки подкатегорий и блюд сохранятся.')) return
    setBusy(true)
    try {
      await write(method, path, body, editor.item)
      await invalidate(client, !product)
      saved()
    } catch (error) {
      if (error instanceof ApiError && (error.uncertain || error.code === 'EDIT_CONFLICT' || error.status === 404)) {
        void invalidate(client, !product)
      }
      const field = error instanceof ApiError && error.code === 'CATEGORY_CYCLE' ? 'category' : 'root'
      setError(field, { message: error instanceof ApiError ? error.message : 'Не удалось сохранить изменения.' })
    } finally { setBusy(false) }
  })

  function issue(field: keyof Values) {
    return errors[field] && <small role="alert">{errors[field]?.message}</small>
  }
  function toggle(field: 'is_active' | 'is_available', label: string) {
    return <div className="line">{label}<Switch type="button" aria-label={label} checked={watch(field)}
      onCheckedChange={value => setValue(field, value, { shouldDirty: true })} /></div>
  }
  return <Modal title={title} close={dismiss}>
    <form onSubmit={event => { event.preventDefault(); void guard(() => submit(event)) }} noValidate>
      <fieldset disabled={busy} className="catalog-form">
        <label>Название<Input {...register('name')} />{issue('name')}</label>
        <label>{product ? 'Категория' : 'Родительская категория'}
          <select className="field" {...register('category')}>
            <option value="">{product ? 'Выберите категорию' : 'Без родителя'}</option>
            <Options rows={rows} exclude={product ? undefined : editor.item?.id} />
          </select>{issue('category')}
        </label>
        <label>Описание<textarea className="field" {...register('description')} />{issue('description')}</label>
        {product && <div className="grid grid-cols-2 gap-3">
          <label>Цена, ₽<Input inputMode="numeric" {...register('price')} />{issue('price')}</label>
          <label>Вес, г<Input inputMode="numeric" {...register('weight')} />{issue('weight')}</label>
        </div>}
        <div className="flex items-center gap-3">
          <Preview url={watch('image_url').trim()} />
          <label className="flex-1 min-w-0">URL фотографии
            <Input placeholder="https://" type="url" {...register('image_url')} />{issue('image_url')}
          </label>
        </div>
        <label>Порядок отображения<Input inputMode="numeric" {...register('sort_order')} />{issue('sort_order')}</label>
        {toggle('is_active', product ? 'Активно' : 'Активна')}
        {product && toggle('is_available', 'Доступно для заказа')}
        {product && (editor.item
          ? <Assignments id={editor.item.id} draft={draft} change={change} busy={linkBusy} pending={pending} />
          : <p>Для назначения модификаторов сначала сохраните блюдо, затем откройте его для редактирования.</p>)}
        {errors.root && <div role="alert" className="notice danger">{errors.root.message}</div>}
        <div className="line">
          <Button type="button" className="outline-btn" onClick={dismiss}>Отмена</Button>
          <Button type="submit" disabled={busy || linkBusy || !!draft}>{busy ? 'Сохранение…' : product && editor.item ? 'Сохранить блюдо' : 'Сохранить'}</Button>
        </div>
      </fieldset>
    </form>
  </Modal>
}
