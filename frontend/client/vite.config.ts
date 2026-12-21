import { defineConfig, type Plugin } from 'vite'
import { allowLocalLogin } from './src/features/auth/local'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

const localLogin: Plugin = {
  name: 'loopback-login',
  apply: 'serve',
  configureServer(server) {
    if (!allowLocalLogin(server.config.command, server.config.mode, server.config.isProduction)) return
    server.middlewares.use('/_local/login', async (req, res) => {
      res.setHeader('Cache-Control', 'no-store')
      if (req.method !== 'POST' || req.socket.remoteAddress !== '127.0.0.1' ||
        req.headers.host !== '127.0.0.1:5174' || req.headers.origin !== 'http://127.0.0.1:5174' ||
        req.headers['x-local-login'] !== '1') {
        res.statusCode = 403
        res.end()
        return
      }
      try {
        const response = await fetch('http://127.0.0.1:8001/_local/login', {
          method: 'POST', headers: { 'X-Local-Client': 'vite' }, redirect: 'error',
          signal: AbortSignal.timeout(5000),
        })
        if (!response.ok) throw new Error()
        res.setHeader('Content-Type', 'application/json')
        res.end(await response.text())
      } catch {
        res.statusCode = 503
        res.end()
      }
    })
  },
}

export default defineConfig(({ command, mode }) => ({
  define: { 'import.meta.env.LOCAL_LOGIN': JSON.stringify(allowLocalLogin(command, mode, process.env.NODE_ENV === 'production')) },
  plugins: [react(), tailwind(), localLogin],
  server: {
    host: '127.0.0.1', port: 5174, strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8001' }, '/media/products': { target: 'http://127.0.0.1:8001' } },
  },
}))
