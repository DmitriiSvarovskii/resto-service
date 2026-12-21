import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwind()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    host: 'localhost', port: 5173, strictPort: true,
    proxy: { '/api': { target: process.env.ADMIN_API_TARGET || 'http://127.0.0.1:8000' }, '/media/products': { target: process.env.ADMIN_API_TARGET || 'http://127.0.0.1:8000' } },
  },
})
