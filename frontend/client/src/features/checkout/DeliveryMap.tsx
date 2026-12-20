import { useCallback, useEffect, useRef, useState } from 'react'
import type { Map as LeafletMap } from 'leaflet'
import { LocateFixed } from 'lucide-react'
import { BottomSheet, Button } from '../../components/ui'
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
  const [ready, loaded] = useState(false)
  const marker = useRef<(value: Point) => void>(() => {})
  const locationRequest = useRef(0)
  const change = useCallback((value: Point) => {
    locationRequest.current++
    inform('')
    pick(value)
  }, [])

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
      locationRequest.current++
      observer?.disconnect()
      map.current?.remove()
      map.current = null
      marker.current = () => {}
    }
  }, [center, attempt, change])

  useEffect(() => {
    if (ready && point) marker.current(point)
  }, [ready, point])

  function locate() {
    const request = ++locationRequest.current
    inform('Определяем местоположение…')
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      if (request !== locationRequest.current) return
      const value = { lat: coords.latitude, lng: coords.longitude }
      map.current?.setView(value, 16)
      change(value)
    }, () => {
      if (request === locationRequest.current) inform('Не удалось определить место. Нажмите на карту.')
    }, { timeout: 10000 })
  }

  return <BottomSheet title="Укажите точку доставки" close={close} footer={<div className="map-actions">
    {failed && <button onClick={() => { loaded(false); fail(false); retry(n => n + 1) }}>Карта недоступна · Повторить</button>}
    {geo && <p role="status">{geo}</p>}
    {navigator.geolocation && <button onClick={locate}><LocateFixed size={18} /> Моё местоположение</button>}
    <Button disabled={!ready || !point || failed} onClick={() => point && save({ lat: +point.lat.toFixed(6), lng: +point.lng.toFixed(6) })}>
      Подтвердить адрес
    </Button>
  </div>}>
    <div ref={node} className="delivery-map" aria-label="Выберите точку нажатием на карту" />
  </BottomSheet>
}
