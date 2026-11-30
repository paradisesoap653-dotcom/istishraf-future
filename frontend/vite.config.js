import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
      '@locales': path.resolve(__dirname, '../locales')
    }
  },
  server: {
    host: '0.0.0.0',
    port: 3000,
    open: false,
    allowedHosts: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:5001',
        changeOrigin: true,
        secure: false
      },
      '/health': {
        target: 'http://127.0.0.1:5001',
        changeOrigin: true,
        secure: false
      }
    }
  },
  preview: {
    host: '0.0.0.0',
    port: 3000,
    allowedHosts: true
  },
  build: {
    outDir: 'webroot',
    emptyOutDir: true,
    rollupOptions: {
      output: {
        // تقسيم المكتبات: الحزمة كانت ملفًا واحدًا بحجم 641KB (‏210KB مضغوطة).
        // تقسيمها يسرّع أول تحميل على الهاتف ويُسقط تحذير حجم الحزمة.
        manualChunks: {
          'vendor-vue': ['vue', 'vue-router', 'vue-i18n'],
          'vendor-d3': ['d3'],
          'vendor-http': ['axios']
        }
      }
    }
  }
})
