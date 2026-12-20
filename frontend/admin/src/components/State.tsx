import { LoaderCircle } from 'lucide-react'
import { Button } from './ui'

export function State({ error, retry, text }: { error?: Error | null; retry?: () => void; text?: string }) {
  return <div className="state" role={error ? 'alert' : 'status'}>
    {error ? <>{error.message}<Button className="outline-btn" onClick={retry}>Повторить</Button></>
      : text || <><LoaderCircle className="animate-spin" /> Загрузка…</>}
  </div>
}
