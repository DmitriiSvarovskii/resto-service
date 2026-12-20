import { useLayoutEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '@fontsource-variable/inter'
import './styles/main.css'
import './styles/cart.css'
import './styles/checkout.css'
import './styles/orders.css'
import { initialize } from './features/auth/telegram'
import { MenuPage } from './app/Menu'

const queries = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 30000, networkMode: 'always' } },
})

function App() {
  useLayoutEffect(initialize, [])
  return <QueryClientProvider client={queries}>
    <BrowserRouter>
      <Routes><Route path="*" element={<MenuPage />} /></Routes>
    </BrowserRouter>
  </QueryClientProvider>
}

createRoot(document.getElementById('root')!).render(<App />)
