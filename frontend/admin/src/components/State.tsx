import { tr, renderMessage } from '@/i18n'
import { LoaderCircle } from 'lucide-react'
import { Button } from './ui'

export function State({ error, retry, text }: { error?: Error | null; retry?: () => void; text?: string }) {
  return <div className="state" role={error ? 'alert' : 'status'}>
    {error ? <>{renderMessage(error.message)}<Button className="outline-btn" onClick={retry}>{tr('navigation.retry')}</Button></>
      : text || <><LoaderCircle className="animate-spin" /> {tr('navigation.loading')}</>}
  </div>
}
