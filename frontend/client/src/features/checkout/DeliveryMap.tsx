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
  const [geo, inform] = useState('')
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
      const [L] = await Promise.all([import('leaflet'), import('leaflet/dist/leaflet.css')])
      if (disposed) return
      const view = L.map(container, { maxBounds: [[-85.05, -180], [85.05, 180]], minZoom: 2 })
      map.current = view
      view.attributionControl.setPrefix('Leaflet')
      view.setView(center ?? [0, 0], center ? 15 : 2)
      const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>',
        referrerPolicy: 'strict-origin-when-cross-origin', noWrap: true, maxZoom: 19,
      })
      tiles.on('tileload', () => fail(false))
      tiles.on('load', () => {
        const visible = tiles.getContainer()?.querySelector('img.leaflet-tile-loaded')
        fail(!visible)
      })
      tiles.addTo(view)
      const pin = L.marker([0, 0], {
        draggable: true, title: 'Точка доставки',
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

  async function locate() {
    if (locationRequest.current || !ready || !map.current) return
    const request = new AbortController()
    locationRequest.current = request
    setLocating(true)
    offerSettings(false)
    inform('Определяем местоположение…')
    const result = await requestLocation(request.signal)
    if (request.signal.aborted || locationRequest.current !== request || !map.current) return
    locationRequest.current = null
    setLocating(false)
    switch (result.kind) {
      case 'success':
        map.current.setView(result.point, 16)
        pick(result.point)
        inform('Место найдено. Проверьте точку на карте.')
        break
      case 'denied':
        offerSettings(result.settings)
        inform(result.settings
          ? 'Нет доступа. Разрешите геолокацию в Telegram или выберите точку вручную.'
          : 'Нет разрешения на геолокацию. Выберите точку вручную.')
        break
      case 'unavailable':
        inform('Геолокация отключена или недоступна. Выберите точку вручную.')
        break
      case 'timeout':
        inform('Время ожидания истекло. Повторите запрос или выберите точку вручную.')
        break
      case 'invalid':
        inform('Получены неверные координаты. Выберите точку вручную.')
        break
      case 'error':
        inform('Не удалось определить место. Повторите запрос или выберите точку вручную.')
        break
      case 'cancelled':
        inform('')
    }
  }

  function openSettings() {
    inform(openLocationSettings()
      ? 'После разрешения доступа нажмите «Моё местоположение».'
      : 'Не удалось открыть настройки. Выберите точку вручную.')
  }

  return <BottomSheet title="Укажите точку доставки" close={close} footer={<div className="map-actions">
    {failed && <button onClick={() => {
      stopLocating()
      loaded(false)
      fail(false)
      retry(n => n + 1)
    }}>Карта недоступна · Повторить</button>}
    {geo && <p role="status">{geo}</p>}
    {settings && <button onClick={openSettings}>Настройки геолокации Telegram</button>}
    <button disabled={!ready || locating || failed} onClick={locate}>
      <LocateFixed size={18} /> Моё местоположение
    </button>
    <Button disabled={!ready || !point || failed} onClick={() => point && save({ lat: +point.lat.toFixed(6), lng: +point.lng.toFixed(6) })}>
      Подтвердить адрес
    </Button>
  </div>}>
    <div ref={node} className="delivery-map" aria-label="Выберите точку нажатием на карту" />
  </BottomSheet>
}
