import { TranslationFields, useContent } from '@/features/content/Translations'
import { languageKey } from '@/features/content/model'
import { tr, renderMessage } from '@/i18n'
import { ApiError } from '@/api/http'
import { discard, useDraft } from '@/hooks/useDraft'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { ImageOff } from 'lucide-react'
import { Button, Input, Modal, Switch } from '@/components/ui'

import { Assignments } from '@/features/modifiers/Assignments'
import { merge } from './CatalogToggle'
import { guardSession, write } from '@/features/auth/session'
import { exclusive } from '@/utils'
import { initial, invalidate, photoUrl, request, schema, tree, type SavedCategory, type SavedProduct, type Category, type Editor, type Values } from './model'

export function Photo({ url, list = false, eager = false }: { url: string | null; list?: boolean; eager?: boolean }) {
  const [failed, setFailed] = useState('')
  if (!url || !photoUrl(url) || url === failed) {
    return <span className="catalog-photo" title={url ? tr('catalog.imageUnavailable') : tr('catalog.noPhoto')}><ImageOff /></span>
  }
  const preview = list && url.startsWith('/media/products/') ? url.replace('.webp', '-256.webp') : url
  const src = failed === preview ? url : preview
  return <img key={src} className="catalog-photo" alt={tr('catalog.photo')} decoding="async"
    loading={eager || !list ? 'eager' : 'lazy'} referrerPolicy="no-referrer"
    src={src} onError={() => setFailed(src)} />
}

export function Options({ rows, exclude }: { rows: Category[]; exclude?: string }) {
  const options = useMemo(() => tree(rows, undefined, exclude), [rows, exclude])
  return options.map(({ row, depth }) =>
    <option key={row.id} value={row.id}>
      {'— '.repeat(Math.min(depth, 5))}{depth > 5 && '[' + (depth + 1) + '] '}{row.name}{!row.is_active && tr('catalog.inactiveOption')}
    </option>)
}

function PhotoPicker({ url, file, select, remove }: {
  url: string; file?: File; select: (value: File) => void; remove: () => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const [preview, show] = useState('')
  const [error, report] = useState<'errors.PHOTO_SIZE' | 'errors.PHOTO_INVALID'>()
  useEffect(() => {
    if (!file) { show(''); return }
    const src = URL.createObjectURL(file)
    show(src)
    return () => URL.revokeObjectURL(src)
  }, [file])
  return <div className="photo-picker">
    <div className="flex items-center gap-3">
      {file && preview ? <img src={preview} className="catalog-photo" alt={tr('catalog.photo')}
        onError={() => report('errors.PHOTO_INVALID')} /> : <Photo key={url} url={url || null} />}
      <input hidden ref={input} type="file" accept="image/jpeg,image/png,image/webp"
        aria-label={tr('catalog.photo')} onChange={event => {
          const next = event.target.files?.[0]
          event.target.value = ''
          if (!next) return
          if (next.size > 20 * 1024 ** 2) { report('errors.PHOTO_SIZE'); return }
          if (!next.size || !['image/jpeg', 'image/png', 'image/webp'].includes(next.type)) {
            report('errors.PHOTO_INVALID')
            return
          }
          report(undefined)
          select(next)
        }} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" className="outline-btn" onClick={() => input.current?.click()}>
          {tr(file || url ? 'photo.replace' : 'photo.choose')}
        </Button>
        {(file || url) && <button type="button" className="link"
          onClick={() => { report(undefined); remove() }}>{tr('photo.remove')}</button>}
      </div>
    </div>
    <p>{tr('photo.hint')}</p>
    {error && <small role="alert">{tr(error)}</small>}
  </div>
}

export function CatalogEditor({ editor, rows, close, saved }: {
  editor: Editor; rows: Category[]; close: () => void; saved: () => void
}) {
  const product = editor.kind === 'products'
  const title = editor.item ? (product ? tr('catalog.editDish') : tr('catalog.editCategory'))
    : (product ? tr('catalog.addDish') : tr('catalog.addCategory'))
  const client = useQueryClient()
  const [guard] = useState(exclusive)
  const [draft, change] = useState<string[]>()
  const [linkBusy, pending] = useState(false)
  const [busy, setBusy] = useState(false)
  const [photo, setPhoto] = useState<File>()
  const { register, watch, handleSubmit, setValue, setError, formState: { errors, isDirty } } =
    useForm<Values>({ defaultValues: initial(editor), resolver: zodResolver(schema(product)) })

  const content = useContent(editor.item, watch('is_active'))
  const dirty = !!photo || isDirty || content.dirty || !!draft
  const saving = busy || linkBusy
  useDraft(dirty, saving)

  function dismiss() {
    if (!saving && discard(dirty)) close()
  }
  const submit = handleSubmit(async values => {
    if (linkBusy || draft) return
    if (values.category && !tree(rows, undefined, product ? undefined : editor.item?.id)
      .some(({ row }) => row.id === values.category)) {
      setError('category', { message: 'catalog.thisCategoryIsNoLongerAvailable' })
      return
    }
    const { method, path, body } = request(editor, values)
    content.apply(body)
    if (photo) body.image_url = null // Include the original photo in the edit conflict check.
    if (!Object.keys(body).length) { close(); return }
    if (!product && editor.item?.is_active && !values.is_active &&
      !window.confirm(tr('catalog.deactivateThisCategoryAllItsSubcategories'))) return
    setBusy(true)
    try {
      const verify = guardSession()
      const row = await write<SavedCategory | SavedProduct>(method, path, body, editor.item, photo)
      verify()
      const before = editor.item
      const stable = before && before.sort_order === row.sort_order && before.name === row.name &&
        before.is_active === row.is_active && ('category_id' in before && 'category_id' in row
          ? before.category_id === row.category_id && before.is_available === row.is_available
          : 'parent_id' in before && 'parent_id' in row && before.parent_id === row.parent_id)
      if (stable) merge(client, row, false)
      else await invalidate(client, !product)
      saved()
    } catch (error) {
      if (error instanceof ApiError) content.serverError(error.code)
      if (error instanceof ApiError && (error.uncertain || error.code === 'EDIT_CONFLICT' || error.status === 404)) {
        void invalidate(client, !product)
      }
      const field = error instanceof ApiError && error.code === 'CATEGORY_CYCLE' ? 'category' : 'root'
      setError(field, { message: error instanceof ApiError ? error.message : 'catalog.couldNotSaveChanges' })
    } finally { setBusy(false); void client.invalidateQueries({ queryKey: languageKey }) }
  })

  function issue(field: keyof Values) {
    return errors[field] && <small role="alert">{renderMessage(errors[field]?.message)}</small>
  }
  function toggle(field: 'is_active' | 'is_available', label: string) {
    return <div className="line">{label}<Switch type="button" aria-label={label} checked={watch(field)}
      onCheckedChange={value => setValue(field, value, { shouldDirty: true })} /></div>
  }
  return <Modal title={title} close={dismiss}>
    <form onSubmit={event => { event.preventDefault(); void guard(async () => {
        if (!content.validate()) return
        setValue('name', content.base.name ?? '')
        setValue('description', content.base.description ?? '')
        await submit(event)
      }) }} noValidate>
      <fieldset disabled={busy} className="catalog-form">
        <TranslationFields content={content} />
        <label>{product ? tr('catalog.category') : tr('catalog.parentCategory')}
          <select className="field" {...register('category')}>
            <option value="">{product ? tr('catalog.selectACategory') : tr('catalog.noParent')}</option>
            <Options rows={rows} exclude={product ? undefined : editor.item?.id} />
          </select>{issue('category')}
        </label>
        {product && <div className="grid grid-cols-2 gap-3">
          <label>{tr('catalog.price')}<Input inputMode="numeric" {...register('price')} />{issue('price')}</label>
          <label>{tr('catalog.weightG')}<Input inputMode="numeric" {...register('weight')} />{issue('weight')}</label>
        </div>}
        {product && <PhotoPicker url={watch('image_url') ?? ''} file={photo} select={setPhoto}
          remove={() => { setPhoto(undefined); setValue('image_url', '', { shouldDirty: true }) }} />}
        <label>{tr('catalog.displayOrder')}<Input inputMode="numeric" {...register('sort_order')} />{issue('sort_order')}</label>
        {toggle('is_active', product ? tr('catalog.activeDish') : tr('catalog.active'))}
        {product && toggle('is_available', tr('catalog.availableToOrder'))}
        {product && (editor.item
          ? <Assignments id={editor.item.id} draft={draft} change={change} busy={linkBusy} pending={pending} />
          : <p>{tr('catalog.saveTheDishAndReopenIt')}</p>)}
        {errors.root && <div role="alert" className="notice danger">{renderMessage(errors.root.message)}</div>}
        <div className="line">
          <Button type="button" className="outline-btn" onClick={dismiss}>{tr('catalog.cancel')}</Button>
          <Button type="submit" disabled={!content.query.data || busy || linkBusy || !!draft}>{busy ? tr('catalog.saving') : product && editor.item ? tr('catalog.saveDish') : tr('catalog.save')}</Button>
        </div>
      </fieldset>
    </form>
  </Modal>
}
