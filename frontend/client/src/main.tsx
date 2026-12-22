import { lazy, Suspense, useLayoutEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '@fontsource-variable/inter'
import './styles/main.css'
import './styles/cart.css'
import './styles/checkout.css'
import { initialize, telegram } from './features/auth/telegram'
import { MenuPage } from './app/Menu'
import { tr } from './i18n'
import { Notice } from './components/ui'

const StaffOrder = lazy(() => import('./features/orders/StaffOrder'))
// Only a routing hint. A signed Telegram launch is required by the server.
const staffLaunch = [
  new URLSearchParams(telegram()?.initData).get('start_param'),
  new URLSearchParams(location.search).get('tgWebAppStartParam'),
].some(value => value?.startsWith('staff_'))

const queries = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 30000, networkMode: 'always' } },
})

function App() {
  useLayoutEffect(initialize, [])
  return <QueryClientProvider client={queries}>
    {staffLaunch
      ? <Suspense fallback={<main className="pad"><Notice>{tr('orders.loading')}</Notice></main>}>
          <StaffOrder />
        </Suspense>
      : <BrowserRouter>
          <Routes><Route path="*" element={<MenuPage />} /></Routes>
        </BrowserRouter>}
  </QueryClientProvider>
}

createRoot(document.getElementById('root')!).render(<App />)
