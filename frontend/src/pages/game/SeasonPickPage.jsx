import { Navigate } from 'react-router-dom'

// 시즌 특별 예측은 이번 라운드 픽 화면 위쪽에 함께 있다 (시안 Game)
function SeasonPickPage() {
  return <Navigate to="/game#season-title" replace />
}

export default SeasonPickPage
