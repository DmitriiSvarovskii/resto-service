import { currentLanguage, tr, type Key } from '../../i18n'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Map as LeafletMap } from 'leaflet'
import { LocateFixed } from 'lucide-react'
import { BottomSheet, Button } from '../../components/ui'
import { openLocationSettings, requestLocation } from '../auth/telegram'
import type { Restaurant } from '../restaurant/Restaurant'
import type { Point } from './model'

interface Props {
  place?: Restaurant
  initial?: Point
  close: () => void
  save: (point: Point) => void
}

export function DeliveryMap({ place, initial, close, save }: Props) {
  const node = useRef<HTMLDivElement>(null)
  const map = useRef<LeafletMap | null>(null)
  const [point, pick] = useState(initial)
  const [center] = useState(() => initial ?? (place?.latitude != null && place.longitude != null
    ? { lat: Number(place.latitude), lng: Number(place.longitude) } : undefined))
  const [failed, fail] = useState(false)
  const [attempt, retry] = useState(0)
  const [geo, inform] = useState<Key | ''>('')
  const [locating, setLocating] = useState(false)
  const [settings, offerSettings] = useState(false)
  const [ready, loaded] = useState(false)
  const marker = useRef<(value: Point) => void>(() => {})
  const locationRequest = useRef<AbortController | null>(null)
  const stopLocating = useCallback(() => {
    locationRequest.current?.abort()
    locationRequest.current = null
    setLocating(false)
    offerSettings(false)
    inform('')
  }, [])
  const change = useCallback((value: Point) => {
    stopLocating()
    pick(value)
  }, [stopLocating])

  useEffect(() => {
    let disposed = false
    let observer: ResizeObserver | undefined
    const container = node.current!
    async function init() {
      const [L] = await Promise.all([
        import('leaflet'), import('leaflet/dist/leaflet.css'), import('../../styles/delivery-map.css'),
      ])
      if (disposed) return
      const view = L.map(container, { maxBounds: [[-85.05, -180], [85.05, 180]], minZoom: 2 })
      map.current = view
      view.attributionControl.setPrefix('Leaflet')
      view.setView(center ?? [0, 0], center ? 15 : 2)
      const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
        referrerPolicy: 'strict-origin-when-cross-origin', noWrap: true, maxZoom: 19,
      })
      tiles.on('tileload', () => fail(false))
      tiles.on('load', () => {
        const visible = tiles.getContainer()?.querySelector('img.leaflet-tile-loaded')
        fail(!visible)
      })
      tiles.addTo(view)
      const pin = L.marker([0, 0], {
        draggable: true, title: tr('map.pin'), alt: tr('map.pin'),
        icon: L.divIcon({ className: 'delivery-pin', iconSize: [28, 28], iconAnchor: [14, 31] }),
      })
      marker.current = value => {
        pin.setLatLng(value).addTo(view)
        if (!view.getBounds().contains(value)) view.panTo(value)
      }
      pin.on('dragstart', stopLocating)
      pin.on('dragend', () => change(pin.getLatLng().wrap()))
      view.on('click', event => change(event.latlng.wrap()))
      observer = new ResizeObserver(() => view.invalidateSize())
      observer.observe(container)
      view.invalidateSize()
      loaded(true)
    }
    void init().catch(() => { if (!disposed) fail(true) })
    return () => {
      disposed = true
      locationRequest.current?.abort()
      locationRequest.current = null
      observer?.disconnect()
      map.current?.remove()
      map.current = null
      marker.current = () => {}
    }
  }, [center, attempt, change, stopLocating])

  useEffect(() => {
    if (ready && point) marker.current(point)
  }, [ready, point])

  const language = currentLanguage()
  useEffect(() => {
    if (!ready) return
    const credit = node.current?.querySelector('.leaflet-control-attribution a[href*="openstreetmap.org/copyright"]')
    if (credit) credit.textContent = tr('map.attribution')
    for (const [selector, label] of [
      ['.leaflet-control-zoom-in', tr('map.in')],
      ['.leaflet-control-zoom-out', tr('map.out')],
      ['.delivery-pin', tr('map.pin')],
    ]) {
      const element = node.current?.querySelector(selector)
      element?.setAttribute('title', label)
      element?.setAttribute('aria-label', label)
    }
  }, [language, ready, point])

  async function locate() {
    if (locationRequest.current || !ready || !map.current) return
    const request = new AbortController()
    locationRequest.current = request
    setLocating(true)
    offerSettings(false)
    inform('map.locating')
    const result = await requestLocation(request.signal)
    if (request.signal.aborted || locationRequest.current !== request || !map.current) return
    locationRequest.current = null
    setLocating(false)
    switch (result.kind) {
      case 'success':
        map.current.setView(result.point, 16)
        pick(result.point)
        inform('map.found')
        break
      case 'denied':
        offerSettings(result.settings)
        inform(result.settings
          ? 'map.denied'
          : 'map.permission')
        break
      case 'unavailable':
        inform('map.unavailable')
        break
      case 'timeout':
        inform('map.timeout')
        break
      case 'invalid':
        inform('map.invalid')
        break
      case 'error':
        inform('map.error')
        break
      case 'cancelled':
        inform('')
    }
  }

  function openSettings() {
    inform(openLocationSettings()
      ? 'map.allowed'
      : 'map.settingsError')
  }

  return <BottomSheet title={tr('map.choose')} close={close} footer={<div className="map-actions">
    {failed && <button onClick={() => {
      stopLocating()
      loaded(false)
      fail(false)
      retry(n => n + 1)
    }}>{tr('map.retry')}</button>}
    {geo && <p role="status">{tr(geo)}</p>}
    {settings && <button onClick={openSettings}>{tr('map.settings')}</button>}
    <button disabled={!ready || locating || failed} onClick={locate}>
      <LocateFixed size={18} /> {tr('map.location')}
    </button>
    <Button disabled={!ready || !point || failed} onClick={() => point && save({ lat: +point.lat.toFixed(6), lng: +point.lng.toFixed(6) })}>
      {tr('map.confirm')}
    </Button>
  </div>}>
    <div ref={node} className="delivery-map" aria-label={tr('map.tap')} />
  </BottomSheet>
}
