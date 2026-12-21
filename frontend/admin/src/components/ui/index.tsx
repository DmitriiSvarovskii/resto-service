import { tr } from '@/i18n'
import type { ComponentProps, ReactNode } from 'react'
import { Slot } from '@radix-ui/react-slot'
import * as Dialog from '@radix-ui/react-dialog'
import * as Toggle from '@radix-ui/react-switch'
import { X } from 'lucide-react'
import { cn } from '@/utils'

export function Button({ asChild, className, ...props }: ComponentProps<'button'> & { asChild?: boolean }) {
  const Component = asChild ? Slot : 'button'
  return <Component className={cn('button', className)} {...props} />
}

export function Input({ className, ...props }: ComponentProps<'input'>) {
  return <input className={cn('field', className)} {...props} />
}

export function Switch(props: ComponentProps<typeof Toggle.Root>) {
  return <Toggle.Root className="switch" {...props}><Toggle.Thumb /></Toggle.Root>
}

export function Modal({ title, children, close, drawer = false }: {
  title: string; children: ReactNode; close: () => void; drawer?: boolean
}) {
  return <Dialog.Root open onOpenChange={open => { if (!open) close() }}>
    <Dialog.Portal>
      <Dialog.Overlay className="overlay" />
      <Dialog.Content className={drawer ? 'drawer' : 'modal'} aria-describedby={undefined}>
        <header className={drawer ? 'drawer-title' : 'panel-head'}>
          <Dialog.Title className={drawer ? 'sr-only' : ''}>{title}</Dialog.Title>
          <Dialog.Close aria-label={tr('navigation.close')} className="icon"><X /></Dialog.Close>
        </header>
        {children}
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
