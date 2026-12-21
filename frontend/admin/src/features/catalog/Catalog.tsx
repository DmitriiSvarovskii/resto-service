import { renderMessage } from '@/i18n'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { get } from '@/features/auth/session'
import { CatalogEditor } from './Editor'
import type { Category, Editor } from './model'
import './catalog.css'

export function useCatalog() {
  const categories = useQuery({
    queryKey: ['categories'],
    queryFn: ({ signal }) => get<Category[]>('/categories', signal),
  })
  const rows = categories.data ?? []
  const names = new Map(rows.map(row => [row.id, row.name]))
  const [editor, edit] = useState<Editor>()
  const [message, notify] = useState<{ text: string; error?: boolean }>()
  const notice = message && <div role={message.error ? 'alert' : 'status'}
    className={'notice ' + (message.error ? 'danger' : 'success')}>{renderMessage(message.text)}</div>
  const modal = editor && <CatalogEditor editor={editor} rows={rows} close={() => edit(undefined)}
    saved={() => {
      notify({ text: editor.kind === 'products' ? 'catalog.dishSaved' : 'catalog.categorySaved' })
      edit(undefined)
    }} />
  return { categories, rows, names, edit, modal, notice, notify }
}
