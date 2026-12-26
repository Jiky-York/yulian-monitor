import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // GitHub Pages 等子路径部署时通过 VITE_BASE 指定；本地开发默认根路径
  base: process.env.VITE_BASE || '/',
})
