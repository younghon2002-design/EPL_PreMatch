import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 개발 서버가 /api·/actuator를 넘길 백엔드. 기본은 로컬(8080).
// 실제 데이터로 보려면 (운영과 같은 플래그, 주소는 AWS 세션마다 바뀐다):
//   $env:API_TARGET="http://<AWS 세션 주소>"; $env:VITE_GAME_SERVER="on"; $env:VITE_NEWS_V2="on"; npm run dev
// 이때 예측 픽·상점 구매·출석·프로필 생성은 운영 DB에 저장된다
const API_TARGET = process.env.API_TARGET ?? 'http://localhost:8080'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // changeOrigin: false — Host를 5173 그대로 둬야 서버의 같은 출처 검사(Origin vs Host)를 지난다.
    // 문자열로 쓰면 Host가 8080으로 바뀌어 로컬에서 뉴스 클릭·게임 쓰기가 403 (영훈 11-29)
    proxy: {
      '/api': { target: API_TARGET, changeOrigin: false },
      '/actuator': { target: API_TARGET, changeOrigin: false },
    },
  },
})
