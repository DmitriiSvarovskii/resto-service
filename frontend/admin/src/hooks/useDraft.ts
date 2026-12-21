import { tr } from '@/i18n'
import { createContext, useContext, useEffect } from 'react'
import { useBlocker } from 'react-router-dom'

export const DraftContext = createContext<((dirty: boolean) => void) | null>(null)

export function discard(dirty: boolean) {
  return !dirty || window.confirm(tr('validation.closeTheFormAndDiscardUnsaved'))
}

// Only one editable route or modal is mounted in the workspace at a time.
export function useDraft(dirty: boolean, busy = false) {
  const report = useContext(DraftContext)
  const blocker = useBlocker(({ currentLocation, nextLocation }) =>
    currentLocation.key !== nextLocation.key && (busy || !discard(dirty)))
  useEffect(() => {
    if (blocker.state === 'blocked') blocker.reset()
  }, [blocker])
  useEffect(() => {
    report?.(dirty)
    if (!dirty) return
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault()
      event.returnValue = true
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      report?.(false)
      window.removeEventListener('beforeunload', warn)
    }
  }, [dirty, report])
}
