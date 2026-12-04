import {defineConfig} from 'vite'
export default defineConfig({
  server: {proxy: {'/api': {target:process.env.VITE_DEV_API || 'http://127.0.0.1:8000', changeOrigin:true}}},
})
