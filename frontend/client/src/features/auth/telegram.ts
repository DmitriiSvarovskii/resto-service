interface Insets { top: number; bottom: number; left: number; right: number }
interface WebApp {
  initData: string
  ready(): void
  expand(): void
  isFullscreen?: boolean
  requestFullscreen?(): void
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

// The SDK object lives for the WebView session, including React remounts.
const started = new WeakSet<WebApp>()

function start(app: WebApp) {
  if (started.has(app)) return
  started.add(app)
  app.ready()
  if (app.isFullscreen) return
  app.expand()
  if (app.isVersionAtLeast('8.0') && typeof app.requestFullscreen === 'function') {
    try {
      app.requestFullscreen()
    } catch {
      // Some clients throw instead of emitting fullscreenFailed. Stay expanded.
    }
  }
}

export function initialize() {
  const app = telegram()
  const viewport = window.visualViewport
  const style = document.documentElement.style
  let frame: number | undefined
  let previousHeight = 0

  function resize() {
    const visual = viewport?.scale === 1 ? viewport : undefined
    const visible = visual?.height || window.innerHeight
    const height = Math.min(visible, app?.viewportHeight || visible)
    if (height > 0) style.setProperty('--viewport', height + 'px')
    style.setProperty('--view-y', Math.max(0, visual?.offsetTop ?? 0) + 'px')
    for (const edge of ['top', 'bottom', 'left', 'right'] as const) {
      style.setProperty('--device-' + edge, (app?.safeAreaInset?.[edge] ?? 0) + 'px')
      style.setProperty('--content-' + edge, (app?.contentSafeAreaInset?.[edge] ?? 0) + 'px')
    }
    const field = document.activeElement
    if (height < previousHeight && visual && field?.matches('input, textarea')) {
      const area = field.closest('main')?.getBoundingClientRect()
      const box = field.getBoundingClientRect()
      if (area && (box.bottom > area.bottom || box.top < area.top)) {
        field.scrollIntoView({ block: 'center', inline: 'nearest' })
      }
    }
    previousHeight = height
  }

  function schedule() {
    frame ??= window.requestAnimationFrame(() => {
      frame = undefined
      resize()
    })
  }

  const events = ['viewportChanged', 'safeAreaChanged', 'contentSafeAreaChanged',
    'fullscreenChanged', 'fullscreenFailed', 'activated']
  events.forEach(event => app?.onEvent(event, schedule))
  window.addEventListener('resize', schedule)
  viewport?.addEventListener('resize', schedule)
  viewport?.addEventListener('scroll', schedule)
  if (app) start(app)
  resize()
  return () => {
    events.forEach(event => app?.offEvent(event, schedule))
    window.removeEventListener('resize', schedule)
    viewport?.removeEventListener('resize', schedule)
    viewport?.removeEventListener('scroll', schedule)
    if (frame !== undefined) window.cancelAnimationFrame(frame)
  }
}
