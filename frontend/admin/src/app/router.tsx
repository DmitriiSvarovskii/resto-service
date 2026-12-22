import { tr } from '@/i18n'
import { Language } from '@/i18n/Language'
import { useTranslation } from 'react-i18next'
import { DraftContext } from '@/hooks/useDraft'
import { Activity, Component, lazy, Suspense, useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { LayoutDashboard, ClipboardList, Layers, Utensils, SlidersHorizontal, Settings,
  Store, LogOut, Menu, Bell, Truck } from 'lucide-react'
import { logout, LogoutPending, sync, useSession } from '@/features/auth/session'
import { State } from '@/components/State'
import { Button, Modal } from '@/components/ui'
import { useRestaurant } from '@/hooks/useRestaurant'
import { HeaderOrders } from '@/features/settings/Controls'

const Login = lazy(() => import('@/pages/Login').then(m => ({ default: m.Login })))
const Overview = lazy(() => import('@/pages/Overview').then(m => ({ default: m.Overview })))
const Orders = lazy(() => import('@/features/orders/Orders').then(m => ({ default: m.Orders })))
const Categories = lazy(() => import('@/features/catalog/Categories').then(m => ({ default: m.Categories })))
const Products = lazy(() => import('@/features/catalog/Products').then(m => ({ default: m.Products })))
const Modifiers = lazy(() => import('@/features/modifiers/Modifiers').then(m => ({ default: m.Modifiers })))
const RestaurantSettings = lazy(() => import('@/features/settings/Settings')
  .then(m => ({ default: m.RestaurantSettings })))
const DeliverySettings = lazy(() => import('@/features/settings/Settings')
  .then(m => ({ default: m.DeliverySettings })))
const Notifications = lazy(() => import('@/features/settings/Notifications'))
const Account = lazy(() => import('@/features/settings/Account').then(m => ({ default: m.Account })))

class SectionBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() { return { failed: true } }

  render() {
    // React.lazy caches a rejected import. Reload the document on explicit retry.
    if (this.state.failed) return <State error={new Error('navigation.couldNotOpenThisSection')}
      retry={() => window.location.reload()} />
    return <Suspense fallback={<State />}>{this.props.children}</Suspense>
  }
}

const sections = [
  ['/', 'navigation.overview', LayoutDashboard], ['/orders', 'navigation.orders', ClipboardList],
  ['/categories', 'navigation.categories', Layers], ['/products', 'navigation.dishes', Utensils],
  ['/modifiers', 'navigation.modifiers', SlidersHorizontal], ['/settings', 'navigation.restaurantSettings', Settings],
  ['/delivery', 'area.settings', Truck],
  ['/notifications', 'bot.title', Bell],
] as const

function Sidebar({ close, dirty }: { close?: () => void; dirty: boolean }) {
  const session = useSession()
  const restaurant = useRestaurant()
  if (!session || session instanceof Error) return null
  const { user } = session
  async function exit() {
    if (dirty && !window.confirm(tr('navigation.signOutAndDiscardUnsavedChanges'))) return
    await logout()
  }
  return <aside className="sidebar">
    <Link to="/" className="brand" onClick={close}><span className="tile"><Utensils /></span>
      <div>Resto Service<small>{tr('navigation.administration')}</small></div></Link>
    <div className="restaurant"><Store />{restaurant.data?.name ?? (restaurant.error ? tr('navigation.failedToLoad') : tr('navigation.loading'))}</div>
    <nav>{sections.map(([path, title, Icon]) =>
      <NavLink key={path} to={path} end onClick={close}><Icon />{tr(title)}</NavLink>)}</nav>
    <div className="profile">
      <span className="tile">{user.first_name[0]}</span>
      <div><b>{user.first_name} {user.last_name}</b><p>{user.login}</p>
        <Link className="link" to="/account" onClick={close}>{tr('navigation.accountSettings')}</Link></div>
      <button className="icon" aria-label={tr('navigation.signOut')} title={tr('navigation.signOut')} onClick={exit}><LogOut /></button>
    </div>
  </aside>
}

export function Router() {
  useTranslation()
  const state = useSession()
  const location = useLocation()
  if (state instanceof LogoutPending) return <State error={state} retry={logout} />
  if (state === undefined || state instanceof Error) return <State error={state} retry={sync} />
  if (!state) return location.pathname === '/login' ? <SectionBoundary><Login /></SectionBoundary> : <Navigate to="/login" replace />
  if (location.pathname === '/login') return <Navigate to="/" replace />
  const paused = !!state.paused
  return <>
    {paused && <div className="state" role="alert">
      {tr('navigation.couldNotVerifyYourSessionYour')}
      <Button className="outline-btn" onClick={() => sync()}>{tr('navigation.retry')}</Button>
      <Button className="outline-btn" onClick={() => logout()}>{tr('navigation.signOut')}</Button>
    </div>}
    {!(paused && /^\/account\/*$/i.test(location.pathname)) && <Activity key={state.user.id} mode={paused ? 'hidden' : 'visible'}>
      <Workspace />
    </Activity>}
  </>
}

function Workspace() {
  const location = useLocation()
  const [dirty, setDirty] = useState(false)
  const [open, setOpen] = useState(false)
  const current = sections.find(([path]) => path === (location.pathname.replace(/\/+$/, '').toLowerCase() || '/'))
  return <>
    <div className="desktop"><Sidebar dirty={dirty} /></div>
    {open && <Modal drawer title={tr('navigation.navigation')} close={() => setOpen(false)}>
      <Sidebar dirty={dirty} close={() => setOpen(false)} />
    </Modal>}
    <main className="workspace">
      <div className="content">
        <header className="page-head">
          <button className="icon menu" aria-label={tr('navigation.openMenu')} onClick={() => setOpen(true)}><Menu /></button>
          <h1>{location.pathname.replace(/\/+$/, '').toLowerCase() === '/account'
            ? tr('navigation.accountSettings') : current ? tr(current[1]) : tr('navigation.404PageNotFound')}</h1>
          <Language />
          <HeaderOrders />
        </header>
        <DraftContext.Provider value={setDirty}>
          <SectionBoundary key={location.pathname}>
            <Routes>
              <Route path="/" element={<Overview />} />
              <Route path="/orders" element={<Orders />} />
              <Route path="/categories" element={<Categories />} />
              <Route path="/products" element={<Products />} />
              <Route path="/modifiers" element={<Modifiers />} />
              <Route path="/settings" element={<RestaurantSettings />} />
              <Route path="/delivery" element={<DeliverySettings />} />
              <Route path="/notifications" element={<Notifications />} />
              <Route path="/account" element={<Account />} />
              <Route path="*" element={<Button asChild><Link to="/">{tr('navigation.backToOverview')}</Link></Button>} />
            </Routes>
          </SectionBoundary>
        </DraftContext.Provider>
      </div>
    </main>
  </>
}
