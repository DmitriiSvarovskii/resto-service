import { currentLanguage, tr } from '../i18n'
import { LanguageSwitch, LanguageContext, useLanguage } from '../i18n/Language'
import { useRef, useLayoutEffect, useEffect, useState, useCallback, useMemo } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { read } from '../api/client'
import { Button, LoadingSkeleton, Notice } from '../components/ui'
import { useLocation, useMatch, useNavigate } from 'react-router-dom'
import { orderPath } from '../features/orders/model'
import { barrier, type Receipt } from '../features/checkout/model'
import { preview as selectionPreview } from '../features/cart/model'
import { CartContext, useCart } from '../features/cart/useCart'
import { CartBar, CartScreen, CartDialog, Feedback } from '../features/cart/Cart'
import { ProductSheet } from '../features/cart/ProductSheet'
import { backButton } from '../features/auth/telegram'
import { useAccess } from '../features/auth/Access'
import { RestaurantHeader, modes, type Mode, type Restaurant } from '../features/restaurant/Restaurant'
import { Catalog } from '../features/catalog/Catalog'
import { sections, type Menu } from '../features/catalog/model'

const loadOrders = () => import('../features/orders/Orders')
const loadCheckout = () => import('../features/checkout/Checkout')

// Keep loaded screens available across navigation, including the mounted checkout draft.
function useScreen<T extends object>(needed: boolean, load: () => Promise<T>) {
  const [screen, setScreen] = useState<T>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (!needed || screen || failed) return
    let active = true
    void load().then(value => { if (active) setScreen(value) }, () => { if (active) setFailed(true) })
    return () => { active = false }
  }, [needed, screen, failed, load])
  return { screen, failed }
}

export function MenuPage() {
  const { access, user, prompt } = useAccess()
  const cache = useQueryClient()
  const owner = useRef(user?.id)
  useLayoutEffect(() => {
    const previous = owner.current
    owner.current = user?.id
    if (previous && previous !== user?.id) {
      cache.removeQueries({ predicate: ({ queryKey }) => queryKey[1] === previous &&
        ['orders', 'order', 'history', 'cart', 'preview'].includes(String(queryKey[0])) })
    }
  }, [cache, user?.id])
  const preference = useLanguage(user)
  const language = currentLanguage()
  const location = useLocation()
  const orders = useMatch('/orders/:id?')
  const browsing = location.pathname === '/' || location.pathname === '/cart'
  const place = useQuery({
    enabled: !orders, staleTime: 0,
    refetchInterval: orders ? false : 30_000, refetchIntervalInBackground: false, refetchOnWindowFocus: 'always',
    queryKey: ['restaurant', language], gcTime: 0, queryFn: ({ signal }) => read<Restaurant>('/restaurant', signal, language),
  })
  const menu = useQuery({
    enabled: browsing, staleTime: 0,
    refetchInterval: location.pathname === '/' ? 60_000 : false,
    refetchOnWindowFocus: 'always', refetchIntervalInBackground: false,
    queryKey: ['menu', language], gcTime: 0, queryFn: ({ signal }) => read<Menu>('/menu', signal, language),
  })
  const server = useCart(user, prompt, !orders)
  const { panel, open, refresh } = server
  const close = useCallback(() => open(current => current === panel ? undefined : current), [open, panel])
  const [choice, choose] = useState<Mode>()
  const settings = place.data?.settings
  const options = settings ? modes(settings) : []
  // Keep the current form mounted while translated restaurant data loads.
  const [previousMode, rememberMode] = useState<Mode>()
  const mode = choice ?? options[0] ?? previousMode
  useEffect(() => { if (mode) rememberMode(mode) }, [mode])
  const delivery = mode === 'DELIVERY' && options.includes(mode) ? settings : undefined
  const [selection, select] = useState<{ owner: string; id: string }>()
  const areas = place.data?.delivery_areas ?? []
  const area = delivery?.delivery_pricing_mode === 'AREA' ? {
    options: areas,
    selected: areas.find(row => selection && selection.owner === user?.id && row.id === selection.id),
    choose: (id: string) => { if (user) select({ owner: user.id, id }) },
  } : undefined
  const rows = useMemo(() => menu.data && sections(menu.data), [menu.data])
  const products = useMemo(() => new Map(
    rows?.flatMap(row => row.products.map(p => [p.id, p] as const)) ?? []
  ), [rows])
  // Only restrict the displayed selection. Never change the cached server quote or totals.
  const availability = useMemo(() => {
    const data = server.data
    if (!browsing || !rows || !data) return { data, mismatch: false }
    let mismatch = false
    let blocked = false
    const items = data.items.map(line => {
      const product = products.get(line.product_id)
      const valid = !!product && (product.modifier_groups.length
        ? selectionPreview(product, line.selected_modifiers.map(m => m.id), line.quantity).valid
        : product.is_available && !line.selected_modifiers.length)
      if (valid === line.is_available) return line
      mismatch = true
      if (valid) return line
      blocked = true
      const issue = !product ? 'PRODUCT_INACTIVE' : !product.is_available ? 'PRODUCT_NOT_AVAILABLE' : 'INVALID_MODIFIERS'
      return { ...line, is_available: false, issues: [issue] }
    })
    return { mismatch, data: blocked ? { ...data, items, can_checkout: false,
      issues: [...new Set([...data.issues, 'CART_INVALID_ITEMS'])] } : data }
  }, [browsing, rows, products, server.data])
  const cart = { ...server, data: availability.data }
  const checked = useRef(false)
  const reloadMenu = menu.refetch
  useEffect(() => {
    if (!availability.mismatch) {
      checked.current = false
      return
    }
    if (checked.current || server.pending || server.fetching || menu.isFetching || server.status) return
    checked.current = true
    if (menu.dataUpdatedAt >= server.updatedAt) void refresh({ cancelRefetch: false })
    else void reloadMenu({ cancelRefetch: false })
  }, [availability.mismatch, server.pending, server.fetching, server.status, server.updatedAt,
    menu.dataUpdatedAt, menu.isFetching, refresh, reloadMenu])
  const navigate = useNavigate()
  const [locked, lock] = useState(false)
  const [receipt, record] = useState<(Receipt & { owner: string })>()
  const ordering = locked || location.pathname === '/checkout'
  const success = !ordering && location.pathname === '/success' && receipt?.owner === user?.id && receipt
  const checkoutPage = useScreen(!!user && ordering, loadCheckout)
  const ordersPage = useScreen(!ordering && !!orders, loadOrders)
  const Checkout = checkoutPage.screen?.Checkout
  const Success = checkoutPage.screen?.Success
  const Orders = ordersPage.screen?.Orders
  const pending = ordering && user && !Checkout ? checkoutPage : !ordering && orders && !Orders ? ordersPage : undefined
  const goOrders = () => navigate('/orders' + location.search, { state: { fromMenu: true } })
  const basket = !ordering && location.pathname === '/cart'
  const home = useCallback(() => navigate('/' + location.search, { replace: true }), [location.search, navigate])
  const returnToCart = useCallback(() => {
    if (location.state?.fromCart) navigate(-1)
    else navigate('/cart' + location.search, { replace: true })
  }, [location, navigate])
  const waiting = !!pending
  useEffect(() => {
    if (waiting) return backButton(ordering ? returnToCart : home)
  }, [waiting, ordering, returnToCart, home])
  const rules = place.data && JSON.stringify([settings?.accepting_orders, place.data.hours_status?.current, place.data.is_active])
  const lastRules = useRef<string | undefined>(undefined)
  const [previousPath, rememberPath] = useState(location.pathname)
  const entered = previousPath !== location.pathname && (basket || ordering)
  const fromOrders = previousPath.startsWith('/orders') && !orders
  const checkCart = fromOrders || (entered && Date.now() - cart.updatedAt > 2000)
  useEffect(() => {
    const changed = rules && lastRules.current && lastRules.current !== rules
    rememberPath(location.pathname)
    if (rules) lastRules.current = rules
    if (user?.client && !orders && !locked && !success && (changed || checkCart)) {
      void refresh({ cancelRefetch: false })
    }
  }, [checkCart, orders, location.pathname, locked, success, user?.client, refresh, rules])
  const back = useCallback(() => {
    if (location.state?.fromMenu) navigate(-1)
    else navigate('/' + location.search, { replace: true })
  }, [location, navigate])
  useEffect(() => {
    if (basket && !panel) return backButton(back)
  }, [basket, panel, back])
  useEffect(() => { open(undefined) }, [location.key, open])
  useEffect(() => {
    if (location.pathname === '/' && menu.data && panel && 'product' in panel && !products.has(panel.product)) {
      close()
    }
  }, [location.pathname, menu.data, panel, products, close])
  return <LanguageContext.Provider value={preference}><CartContext.Provider value={checkCart ? { ...cart, fetching: true } : cart}>
    <div className="store" hidden={basket || ordering || !!success || !!orders}>
      <main>
        {access}
        <RestaurantHeader orders={goOrders} data={place.data} choice={choice} choose={choose} />
        {place.isPending && <div role="status" className="pad hint">{tr('menu.restaurant')}</div>}
        {place.error && <Notice retry={() => place.refetch()}>{tr('menu.infoError')}</Notice>}
        {menu.error && <Notice retry={() => menu.refetch()}>{tr('menu.error')}</Notice>}
        {menu.isPending && <LoadingSkeleton />}
        <Catalog rows={rows} visible={location.pathname === '/' && !ordering} />
      </main>
      <Feedback />
      <CartBar delivery={delivery} go={() => navigate('/cart' + location.search, { state: { fromMenu: true } })} />
    </div>
    {ordering && !user && <main><LanguageSwitch /><Notice>{prompt}</Notice><Button onClick={home}>{tr('common.menu')}</Button></main>}
    {pending && <main>{pending.failed
      ? <Notice retry={() => window.location.reload()}>{tr('menu.error')}</Notice>
      : <LoadingSkeleton />}
      <Button onClick={ordering ? returnToCart : home}>{tr('common.back')}</Button>
    </main>}
    {user && Checkout && <Checkout area={area} key={user.id} user={user} active={ordering} mode={mode} choose={choose}
      place={place.data} lock={lock} back={returnToCart} done={result => {
        select(undefined)
        cache.removeQueries({ queryKey: ['orders', user.id], exact: true })
        record({ ...result, owner: user.id })
        navigate('/success' + location.search, { replace: true })
      }} />}
    {success && Success && <Success receipt={success} home={home}
      track={() => navigate(orderPath(success.id) + location.search, { replace: true })} />}
    {!ordering && orders && Orders && <Orders user={user} id={orders.params.id} home={home} prompt={prompt} />}
    {basket && <CartScreen availabilityBlocked={cart.data !== server.data} area={area} mode={mode} place={place.data} user={user ?? undefined} reason={barrier(cart.data, place.data, mode)}
      checkout={() => navigate('/checkout' + location.search, { state: { fromCart: true } })} products={products} back={back} delivery={delivery} modeKnown={options.includes(mode)} />}
    {panel && ('product' in panel
      ? <ProductSheet key={panel.product} id={panel.product} edit={panel.edit} close={close} />
      : <CartDialog close={close} />)}
  </CartContext.Provider></LanguageContext.Provider>
}
