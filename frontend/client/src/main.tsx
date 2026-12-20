import { createRoot } from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '@fontsource-variable/inter'
import './styles/main.css'
import './styles/cart.css'
import './styles/checkout.css'
import './styles/orders.css'
import { MenuPage } from './app/Menu'

const queries = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 30000, networkMode: 'always' } },
})

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={queries}>
    <BrowserRouter>
      <Routes><Route path="*" element={<MenuPage />} /></Routes>
    </BrowserRouter>
  </QueryClientProvider>,
)
