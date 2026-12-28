import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 生产环境经网关同源部署（/ → 静态文件，/api → 后端）。
// 资源基路径由 VITE_BASE 控制，缺省值见下。
export default defineConfig({
  plugins: [vue()],
  base: process.env.VITE_BASE || '/app/',
  build: {
    outDir: 'dist',
    emptyOutDir: true
  },
  server: {
    port: 5173
  }
})
