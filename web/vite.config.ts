import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In production FastAPI serves ./dist on http://<laptop>:8000.
// During development `pnpm dev` proxies /api and /ws to the backend.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
  build: { outDir: 'dist', sourcemap: false },
})
