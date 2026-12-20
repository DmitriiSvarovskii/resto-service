import { afterEach, expect, it, vi } from 'vitest'
import { initialize } from './telegram'

function events() {
  const handlers = new Map<string, Set<() => void>>()
  function add(name: string, handler: () => void) {
    if (!handlers.has(name)) handlers.set(name, new Set())
    handlers.get(name)!.add(handler)
  }
  function remove(name: string, handler: () => void) {
    handlers.get(name)?.delete(handler)
  }
  return {
    add, remove,
    emit: (name: string) => handlers.get(name)?.forEach(handler => handler()),
    count: () => [...handlers.values()].reduce((total, set) => total + set.size, 0),
  }
}

function setup(browser = false) {
  const sdk = events()
  const screen = events()
  const visual = events()
  const values = new Map<string, string>()
  const frames = new Map<number, () => void>()
  let next = 0
  const app = {
    initData: 'signed', ready: vi.fn(), expand: vi.fn(), isFullscreen: false,
    requestFullscreen: vi.fn<() => void>(), isVersionAtLeast: vi.fn((v: string) => v === '8.0'),
    viewportHeight: 800, safeAreaInset: { top: 44, right: 0, bottom: 34, left: 0 },
    contentSafeAreaInset: { top: 48, right: 0, bottom: 0, left: 0 },
    onEvent: sdk.add, offEvent: sdk.remove,
  }
  const viewport = {
    height: 820, scale: 1, offsetTop: 0, addEventListener: visual.add, removeEventListener: visual.remove,
  }
  const win = {
    Telegram: browser ? undefined : { WebApp: app },
    visualViewport: viewport, innerHeight: 860,
    addEventListener: screen.add, removeEventListener: screen.remove,
    requestAnimationFrame: (fn: () => void) => {
      const id = next++
      frames.set(id, fn)
      return id
    },
    cancelAnimationFrame: (id: number) => frames.delete(id),
  }
  vi.stubGlobal('window', win)
  vi.stubGlobal('document', { documentElement: { style: {
    setProperty: (key: string, value: string) => values.set(key, value),
  } } })
  function flush() {
    const callbacks = [...frames.values()]
    frames.clear()
    callbacks.forEach(callback => callback())
  }
  return { app, viewport, win, values, sdk, screen, visual, frames, flush }
}

afterEach(() => { vi.unstubAllGlobals() })

it('requests native fullscreen once on a supported launch', () => {
  const { app } = setup()
  const release = initialize()
  expect(app.ready).toHaveBeenCalledOnce()
  expect(app.expand).toHaveBeenCalledOnce()
  expect(app.isVersionAtLeast).toHaveBeenCalledWith('8.0')
  expect(app.requestFullscreen).toHaveBeenCalledOnce()
  release()
})

it('keeps expansion on older clients or when the method is missing', () => {
  const old = setup()
  old.app.isVersionAtLeast.mockReturnValue(false)
  initialize()()
  expect(old.app.expand).toHaveBeenCalledOnce()
  expect(old.app.requestFullscreen).not.toHaveBeenCalled()
  const partial = setup()
  Reflect.deleteProperty(partial.app, 'requestFullscreen')
  initialize()()
  expect(partial.app.expand).toHaveBeenCalledOnce()
})

it('respects existing fullscreen and a voluntary exit across navigation', () => {
  const { app, sdk, win, flush } = setup()
  app.isFullscreen = true
  const release = initialize()
  app.isFullscreen = false
  sdk.emit('fullscreenChanged')
  for (const pathname of ['/orders', '/orders/123', '/cart', '/']) {
    Object.assign(win, { location: { pathname } })
    sdk.emit('activated')
    flush()
  }
  release()
  initialize()()
  expect(app.requestFullscreen).not.toHaveBeenCalled()
  expect(app.expand).not.toHaveBeenCalled()
})

it('does not re-enter fullscreen after a successful request followed by an exit', () => {
  const { app, sdk, flush } = setup()
  const release = initialize()
  for (const state of [true, false]) {
    app.isFullscreen = state
    sdk.emit('fullscreenChanged')
    flush()
  }
  sdk.emit('activated')
  flush()
  expect(app.requestFullscreen).toHaveBeenCalledOnce()
  release()
})

it('keeps updating geometry after an exception or fullscreenFailed without retrying', () => {
  const { app, sdk, values, flush } = setup()
  app.requestFullscreen.mockImplementation(() => { throw new Error('Unsupported') })
  const release = initialize()
  app.viewportHeight = 600
  sdk.emit('fullscreenFailed')
  flush()
  expect(values.get('--viewport')).toBe('600px')
  expect(app.requestFullscreen).toHaveBeenCalledOnce()
  release()
})

it('handles the StrictMode setup-cleanup-setup cycle and removes pending work', () => {
  const { sdk, app, screen, visual, frames } = setup()
  initialize()()
  const release = initialize()
  expect(app.ready).toHaveBeenCalledOnce()
  expect(app.requestFullscreen).toHaveBeenCalledOnce()
  expect([sdk.count(), screen.count(), visual.count()]).toEqual([6, 1, 2])
  sdk.emit('viewportChanged')
  expect(frames.size).toBe(1)
  release()
  expect([sdk.count(), screen.count(), visual.count(), frames.size]).toEqual([0, 0, 0, 0])
})

it('synchronizes all four edges and batches bursts into one frame', () => {
  const { app, sdk, screen, visual, frames, values, flush } = setup()
  const release = initialize()
  expect(values.get('--device-top')).toBe('44px')
  app.safeAreaInset = { top: 0, bottom: 21, left: 44, right: 40 }
  app.contentSafeAreaInset = { top: 32, bottom: 1, left: 2, right: 3 }
  sdk.emit('safeAreaChanged')
  sdk.emit('contentSafeAreaChanged')
  screen.emit('resize')
  visual.emit('resize')
  expect(frames.size).toBe(1)
  flush()
  for (const edge of ['top', 'bottom', 'left', 'right'] as const) {
    expect(values.get('--device-' + edge)).toBe(app.safeAreaInset[edge] + 'px')
    expect(values.get('--content-' + edge)).toBe(app.contentSafeAreaInset[edge] + 'px')
  }
  release()
})

it('uses the visible keyboard viewport and brings a covered input into view', () => {
  const { viewport, visual, values, flush } = setup()
  const release = initialize()
  const scrollIntoView = vi.fn()
  Object.assign(document, { activeElement: {
    matches: () => true, scrollIntoView,
    closest: () => ({ getBoundingClientRect: () => ({ top: 92, bottom: 270 }) }),
    getBoundingClientRect: () => ({ top: 350, bottom: 400 }),
  } })
  viewport.height = 360
  viewport.offsetTop = 18
  visual.emit('resize')
  visual.emit('scroll')
  flush()
  expect(values.get('--viewport')).toBe('360px')
  expect(values.get('--view-y')).toBe('18px')
  expect(scrollIntoView).toHaveBeenCalledOnce()
  release()
})

it('supports a browser without Telegram and preserves pinch zoom', () => {
  const { viewport, values, screen, flush } = setup(true)
  const release = initialize()
  expect(values.get('--viewport')).toBe('820px')
  expect(values.get('--content-top')).toBe('0px')
  viewport.scale = 2
  viewport.height = 410
  screen.emit('resize')
  flush()
  expect(values.get('--viewport')).toBe('860px')
  release()
})
