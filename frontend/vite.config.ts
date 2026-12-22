import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'

// uni-app（Vue3 + Vite）构建配置；小程序与 H5 共用
export default defineConfig({
  plugins: [uni()],
  server: {
    host: '0.0.0.0',
    port: 10086,
  },
})
