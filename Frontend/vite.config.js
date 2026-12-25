import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../Frontend/dist',
    emptyOutDir: true,
  },
  server: {
    // Permite abrir el dev server a través de un túnel de Cloudflare (pruebas)
    allowedHosts: ['.trycloudflare.com', '.lhr.life', '.localhost.run'],
    proxy: {
      '^/(productos|clientes|ventas|reportes|auth|facturas|organizacion|promociones|vendedores|proveedores|gastos|compras|recepciones|etiquetas|empleados|contabilidad|img)(/.*)?$': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    }
  }
})
