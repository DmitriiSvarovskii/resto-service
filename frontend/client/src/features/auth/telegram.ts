interface Insets { top: number; bottom: number; left: number; right: number }
interface WebApp {
  initData: string
  ready(): void
  expand(): void
  viewportHeight: number
  safeAreaInset?: Insets
  contentSafeAreaInset?: Insets
  isVersionAtLeast(version: string): boolean
  onEvent(event: string, handler: () => void): void
  offEvent(event: string, handler: () => void): void
  BackButton?: {
    show(): void
    hide(): void
    onClick(handler: () => void): void
    offClick(handler: () => void): void
  }
}

declare global {
  interface Window { Telegram?: { WebApp?: WebApp } }
}

export function telegram() {
  const app = typeof window !== 'undefined' ? window.Telegram?.WebApp : undefined
  return app?.initData ? app : undefined
}

export function backButton(close: () => void) {
  const app = telegram()
  const button = app?.BackButton
  if (!button || !app?.isVersionAtLeast('6.1')) return
  button.onClick(close)
  button.show()
  return () => { button.offClick(close); button.hide() }
}

export function initialize() {
  const app = telegram()
  const viewport = window.visualViewport
  const style = document.documentElement.style
  function resize() {
    const visible = viewport && viewport.scale === 1 ? viewport.height : window.innerHeight
    const height = Math.min(visible, app?.viewportHeight || visible)
    if (height > 0) style.setProperty('--viewport', height + 'px')
    for (const edge of ['top', 'bottom', 'left', 'right'] as const) {
      style.setProperty('--device-' + edge, (app?.safeAreaInset?.[edge] ?? 0) + 'px')
      style.setProperty('--content-' + edge, (app?.contentSafeAreaInset?.[edge] ?? 0) + 'px')
    }
  }
  const events = ['viewportChanged', 'safeAreaChanged', 'contentSafeAreaChanged']
  events.forEach(event => app?.onEvent(event, resize))
  window.addEventListener('resize', resize)
  viewport?.addEventListener('resize', resize)
  app?.ready()
  app?.expand()
  resize()
  return () => {
    events.forEach(event => app?.offEvent(event, resize))
    window.removeEventListener('resize', resize)
    viewport?.removeEventListener('resize', resize)
  }
}
