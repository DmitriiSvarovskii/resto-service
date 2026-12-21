import i18n, { tr } from '@/i18n'
import * as L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const tileSize = 256
const world = L.latLngBounds([-85.05112878, -180], [85.05112878, 180])

// With noWrap the entire viewport must fit inside one projected world.
function minimumZoom(element: HTMLElement) {
  const size = Math.max(element.clientWidth, element.clientHeight, tileSize)
  return Math.max(1, Math.ceil(Math.log2(size / tileSize)))
}

export function createMap(element: HTMLElement, select: (point: L.LatLng) => void,
  availability: (available: boolean) => void) {
  const map = L.map(element, {
    minZoom: minimumZoom(element), maxZoom: 19, maxBounds: world,
    maxBoundsViscosity: 1, scrollWheelZoom: 'center',
  })
  map.attributionControl.setPrefix('Leaflet')
  const icon = L.divIcon({ className: 'restaurant-pin', iconSize: [24, 24], iconAnchor: [12, 24] })
  let marker: L.Marker | undefined
  function translateMap() {
    for (const [direction, key] of [['in', 'settings.zoomIn'], ['out', 'settings.zoomOut']] as const) {
      const button = element.querySelector<HTMLElement>('.leaflet-control-zoom-' + direction)
      if (button) {
        button.title = tr(key)
        button.setAttribute('aria-label', button.title)
      }
    }
    const pin = marker?.getElement()
    if (pin) {
      pin.title = tr('settings.restaurantLocation')
      pin.setAttribute('aria-label', pin.title)
    }
  }
  translateMap()
  i18n.on('languageChanged', translateMap)
  let disabled = false
  let previous: string | undefined
  function resize() {
    if (!element.clientWidth || !element.clientHeight) return
    map.invalidateSize({ animate: false })
    map.setMinZoom(minimumZoom(element))
    map.panInsideBounds(world, { animate: false })
  }
  const frame = requestAnimationFrame(resize)
  const observer = new ResizeObserver(resize)
  observer.observe(element)

  function pick(point: L.LatLng) {
    if (disabled) return
    if (Math.abs(point.lng) <= 180 && Math.abs(point.lat) <= 85.05112878) select(point)
    else if (marker && previous) {
      const [lat, lng] = previous.split(':')
      marker.setLatLng([Number(lat), Number(lng)])
    }
  }
  map.on('click', event => pick(event.latlng))
  const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    tileSize, maxZoom: 19, noWrap: true, updateWhenIdle: true, referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>',
  })

  // Leaflet also fires load after failed requests. Only evaluate the visible
  // tiles of the current zoom, excluding the off-screen buffer and old views.
  const results = new Map<HTMLImageElement, { coords: L.Coords; loaded: boolean }>()
  function checkTiles() {
    if (tiles.isLoading()) return
    const bounds = map.getPixelBounds()
    let failed = false
    for (const { coords, loaded } of results.values()) {
      if (coords.z !== map.getZoom()) continue
      const start = L.point(coords.x * tileSize, coords.y * tileSize)
      if (!bounds.overlaps(L.bounds(start, start.add([tileSize, tileSize])))) continue
      if (loaded) {
        availability(true)
        return
      }
      failed = true
    }
    if (failed) availability(false)
  }
  tiles.on('tileload', event => { results.set(event.tile, { coords: event.coords, loaded: true }) })
  tiles.on('tileerror', event => { results.set(event.tile, { coords: event.coords, loaded: false }) })
  tiles.on('tileunload', event => { results.delete(event.tile) })
  tiles.on('load', checkTiles)
  tiles.addTo(map)
  map.on('moveend', checkTiles)

  return {
    retry() { tiles.redraw() },
    sync(latitude: string, longitude: string, locked: boolean) {
      disabled = locked
      const key = latitude + ':' + longitude
      if (key !== previous) {
        const first = previous === undefined
        previous = key
        if (!latitude || !longitude) {
          marker?.remove()
          marker = undefined
          map.setView([0, 0], map.getMinZoom(), { animate: false })
        } else {
          const position = L.latLng(Number(latitude), Number(longitude))
          if (first || !marker || !map.getBounds().contains(position)) {
            map.setView(position, !marker ? 15 : map.getZoom(), { animate: false })
          }
          if (marker) marker.setLatLng(position)
          else {
            marker = L.marker(position, { icon, draggable: true, title: tr('settings.restaurantLocation') }).addTo(map)
            translateMap()
            marker.on('dragend', () => { if (marker) pick(marker.getLatLng()) })
          }
        }
      }
      if (locked) marker?.dragging?.disable()
      else marker?.dragging?.enable()
    },
    remove() {
      i18n.off('languageChanged', translateMap)
      cancelAnimationFrame(frame)
      observer.disconnect()
      map.off('moveend', checkTiles)
      tiles.off('load', checkTiles)
      results.clear()
      map.remove()
    },
  }
}
