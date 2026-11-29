import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // changeOrigin: false — Host를 5173 그대로 둬야 서버의 같은 출처 검사(Origin vs Host)를 지난다.
    // 문자열로 쓰면 Host가 8080으로 바뀌어 로컬에서 뉴스 클릭·게임 쓰기가 403 (영훈 11-29)
    proxy: {
      '/api': { target: 'http://localhost:8080', changeOrigin: false },
      '/actuator': { target: 'http://localhost:8080', changeOrigin: false },
    },
  },
})
