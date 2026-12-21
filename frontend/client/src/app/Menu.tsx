import { currentLanguage, tr } from '../i18n'
import { LanguageSwitch, LanguageContext, useLanguage } from '../i18n/Language'
import { useEffect, useState, useCallback, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { read } from '../api/client'
import { Button, LoadingSkeleton, Notice } from '../components/ui'
import { useLocation, useMatch, useNavigate } from 'react-router-dom'
import { Orders } from '../features/orders/Orders'
import { orderPath } from '../features/orders/model'
import { Checkout, Success } from '../features/checkout/Checkout'
import { barrier, type Receipt } from '../features/checkout/model'
import { CartContext, useCart } from '../features/cart/useCart'
import { CartBar, CartScreen, CartDialog, Feedback } from '../features/cart/Cart'
import { ProductSheet } from '../features/cart/ProductSheet'
import { backButton } from '../features/auth/telegram'
import { useAccess } from '../features/auth/Access'
import { RestaurantHeader, modes, type Mode, type Restaurant } from '../features/restaurant/Restaurant'
import { Catalog } from '../features/catalog/Catalog'
import { sections, type Menu } from '../features/catalog/model'

export function MenuPage() {
  const { access, user, prompt } = useAccess()
  const preference = useLanguage(user)
  const language = currentLanguage()
  const place = useQuery({
    refetchInterval: 30_000, refetchIntervalInBackground: false, refetchOnWindowFocus: 'always',
    queryKey: ['restaurant', language], gcTime: 0, queryFn: ({ signal }) => read<Restaurant>('/restaurant', signal, language),
  })
  const location = useLocation()
  const menu = useQuery({
    refetchInterval: location.pathname === '/' ? 60_000 : false,
    refetchOnWindowFocus: 'always', refetchIntervalInBackground: false,
    queryKey: ['menu', language], gcTime: 0, queryFn: ({ signal }) => read<Menu>('/menu', signal, language),
  })
  const cart = useCart(user, prompt)
  const { panel, open, refresh } = cart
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
  const products = useMemo(() => new Map(menu.data
    ? sections(menu.data).flatMap(row => row.products.map(p => [p.id, p] as const)) : []), [menu.data])
  const navigate = useNavigate()
  const [locked, lock] = useState(false)
  const [receipt, record] = useState<(Receipt & { owner: string })>()
  const ordering = locked || location.pathname === '/checkout'
  const success = !ordering && location.pathname === '/success' && receipt?.owner === user?.id && receipt
  const orders = useMatch('/orders/:id?')
  const goOrders = () => navigate('/orders' + location.search, { state: { fromMenu: true } })
  const basket = !ordering && location.pathname === '/cart'
  const home = useCallback(() => navigate('/' + location.search, { replace: true }), [location.search, navigate])
  const returnToCart = useCallback(() => {
    if (location.state?.fromCart) navigate(-1)
    else navigate('/cart' + location.search, { replace: true })
  }, [location, navigate])
  useEffect(() => {
    if (user?.client && !locked && !success) void refresh({ cancelRefetch: false })
  }, [basket, ordering, locked, success, user?.client, refresh, settings?.accepting_orders, place.data?.hours_status?.current, place.data?.is_active])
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
  return <LanguageContext.Provider value={preference}><CartContext.Provider value={cart}>
    <div className="store" hidden={basket || ordering || !!success || !!orders}>
      <main>
        {access}
        <RestaurantHeader orders={goOrders} data={place.data} choice={choice} choose={choose} />
        {place.isPending && <div role="status" className="pad hint">{tr('menu.restaurant')}</div>}
        {place.error && <Notice retry={() => place.refetch()}>{tr('menu.infoError')}</Notice>}
        {menu.error && <Notice retry={() => menu.refetch()}>{tr('menu.error')}</Notice>}
        {menu.isPending && <LoadingSkeleton />}
        <Catalog menu={menu.data} />
      </main>
      <Feedback />
      <CartBar delivery={delivery} go={() => navigate('/cart' + location.search, { state: { fromMenu: true } })} />
    </div>
    {ordering && !user && <main><LanguageSwitch /><Notice>{prompt}</Notice><Button onClick={home}>{tr('common.menu')}</Button></main>}
    {user && <Checkout area={area} key={user.id} user={user} active={ordering} mode={mode} choose={choose}
      place={place.data} lock={lock} back={returnToCart} done={result => {
        select(undefined)
        record({ ...result, owner: user.id })
        navigate('/success' + location.search, { replace: true })
      }} />}
    {success && <Success receipt={success} home={home}
      track={() => navigate(orderPath(success.id) + location.search, { replace: true })} />}
    {!ordering && orders && <Orders user={user} id={orders.params.id} home={home} prompt={prompt} />}
    {basket && <CartScreen area={area} mode={mode} place={place.data} user={user ?? undefined} reason={barrier(cart.data, place.data, mode)}
      checkout={() => navigate('/checkout' + location.search, { state: { fromCart: true } })} products={products} back={back} delivery={delivery} modeKnown={options.includes(mode)} />}
    {panel && ('product' in panel
      ? <ProductSheet key={panel.product} id={panel.product} edit={panel.edit} close={close} />
      : <CartDialog close={close} />)}
  </CartContext.Provider></LanguageContext.Provider>
}
