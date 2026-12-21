import { tr } from '../i18n'
import { LanguageSwitch } from '../i18n/Language'
import { useEffect, useRef, type ComponentProps, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { backButton } from '../features/auth/telegram'

export function Button(props: ComponentProps<'button'>) {
  return <button type="button" className="action" {...props} />
}

export function IconButton({ label, ...props }: ComponentProps<'button'> & { label: string }) {
  return <button type="button" className="icon" aria-label={label} {...props} />
}

export function Notice({ children, retry }: { children: ReactNode; retry?: () => void }) {
  return <div className="notice" role={retry ? 'alert' : 'status'}>
    <p>{children}</p>
    {retry && <Button onClick={retry}>{tr('common.retry')}</Button>}
  </div>
}

export function LoadingSkeleton() {
  return <div role="status" aria-label={tr('menu.loading')} className="skeleton pad">
    <div className="placeholder" />
    <div className="grid grid-cols-2 gap-3">
      {[1, 2, 3, 4].map(i => <div className="placeholder aspect-square" key={i} />)}
    </div>
  </div>
}

export function BottomSheet({ title, children, close, detail, footer }: {
  detail?: boolean; footer?: ReactNode; title: string; children: ReactNode; close: () => void
}) {
  const start = useRef(0)
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    const release = backButton(close)
    return () => { release?.(); dialog.close() }
  }, [close])
  return <dialog ref={ref} aria-label={title} onCancel={event => { event.preventDefault(); close() }}
    onClick={event => { if (event.target === event.currentTarget) close() }}>
    <div className={detail ? 'sheet detail' : 'sheet'}>
      {detail ? <>
        <div className="grip" aria-hidden onPointerDown={event => {
          start.current = event.clientY
          event.currentTarget.setPointerCapture(event.pointerId)
        }} onPointerUp={event => {
          if (event.currentTarget.hasPointerCapture(event.pointerId) && event.clientY - start.current > 72) close()
        }} />
        <LanguageSwitch />
        <IconButton className="dismiss" label={tr('common.close')} onClick={close}><X /></IconButton>
      </> : <header className="flex items-center justify-between gap-2">
        <h2>{title}</h2><LanguageSwitch /><IconButton label={tr('common.close')} onClick={close}><X /></IconButton>
      </header>}
      <div className="sheet-body">{children}</div>
      {footer}
    </div>
  </dialog>
}
