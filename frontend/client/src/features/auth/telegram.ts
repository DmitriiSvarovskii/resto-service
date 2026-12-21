interface Insets { top: number; bottom: number; left: number; right: number }
interface Coordinates { latitude: number; longitude: number }
interface LocationManager {
  readonly isInited: boolean
  readonly isLocationAvailable: boolean
  readonly isAccessRequested: boolean
  readonly isAccessGranted: boolean
  init(callback: () => void): void
  getLocation(callback: (value: Coordinates | null) => void): void
  openSettings?(): void
}
interface WebApp {
  initData: string
  initDataUnsafe?: { user?: { language_code?: string } }
  LocationManager?: LocationManager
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

type LocationResult =
  | { kind: 'success'; point: { lat: number; lng: number } }
  | { kind: 'denied'; settings: boolean }
  | { kind: 'unavailable' | 'timeout' | 'invalid' | 'error' | 'cancelled' }

const initializing = new WeakMap<LocationManager, Promise<void>>()

function initLocation(manager: LocationManager): Promise<void> {
  const pending = initializing.get(manager)
  if (pending) return pending
  const task = new Promise<void>((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error('timeout')), 10000)
    try {
      manager.init(() => {
        window.clearTimeout(timer)
        resolve()
      })
    } catch (error) {
      window.clearTimeout(timer)
      reject(error)
    }
  }).finally(() => initializing.delete(manager))
  initializing.set(manager, task)
  return task
}

function position(value: Coordinates | undefined): LocationResult {
  if (!value) return { kind: 'invalid' }
  const { latitude: lat, longitude: lng } = value
  if (!Number.isFinite(lat) || Math.abs(lat) > 90 || !Number.isFinite(lng) || Math.abs(lng) > 180) {
    return { kind: 'invalid' }
  }
  return { kind: 'success', point: { lat, lng } }
}

function denied(manager: LocationManager): LocationResult {
  return { kind: 'denied', settings: typeof manager.openSettings === 'function' }
}

export function openLocationSettings(): boolean {
  try {
    const manager = telegram()?.LocationManager
    if (!manager?.isInited || typeof manager.openSettings !== 'function') return false
    manager.openSettings()
    return true
  } catch {
    return false
  }
}

// Only a missing native capability permits a browser request, never a native refusal.
export async function requestLocation(signal: AbortSignal): Promise<LocationResult> {
  try {
    if (signal.aborted || document.hidden) return { kind: 'cancelled' }
    const app = telegram()
    const sdk = app?.isVersionAtLeast?.('8.0') ? app.LocationManager : undefined
    const manager = sdk && typeof sdk.init === 'function' && typeof sdk.getLocation === 'function'
      ? sdk : undefined
    if (manager) {
      if (!manager.isInited) await initLocation(manager)
      if (signal.aborted || document.hidden) return { kind: 'cancelled' }
      if (!manager.isInited) return { kind: 'error' }
      if (manager.isAccessRequested && !manager.isAccessGranted) return denied(manager)
      if (!manager.isLocationAvailable) return { kind: 'unavailable' }
    } else if (sdk?.isAccessRequested && !sdk.isAccessGranted) {
      return denied(sdk)
    }
    return await new Promise<LocationResult>(resolve => {
      const timer = window.setTimeout(() => finish({ kind: 'timeout' }), 15000)
      function cancel() { finish({ kind: 'cancelled' }) }
      function finish(result: LocationResult) {
        window.clearTimeout(timer)
        signal.removeEventListener('abort', cancel)
        resolve(result)
      }
      signal.addEventListener('abort', cancel, { once: true })
      try {
        if (manager) {
          manager.getLocation(value => finish(value === null ? denied(manager) : position(value)))
        } else if (typeof navigator.geolocation?.getCurrentPosition === 'function') {
          navigator.geolocation.getCurrentPosition(
            result => finish(position(result.coords)),
            error => finish(error.code === 1 ? { kind: 'denied', settings: false }
              : { kind: error.code === 3 ? 'timeout' : 'unavailable' }),
            { timeout: 15000 },
          )
        } else finish({ kind: 'unavailable' })
      } catch {
        finish({ kind: 'error' })
      }
    })
  } catch (error) {
    return { kind: error instanceof Error && error.message === 'timeout' ? 'timeout' : 'error' }
  }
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
