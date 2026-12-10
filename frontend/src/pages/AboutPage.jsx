import { Navigate } from 'react-router-dom'

// 예전 '모델 › 작동 원리'(/model/about). 12-10 시안에서 '모델' 화면 하나로 합쳤다 → 그 화면의 '작동 원리' 보기로 보낸다
// (예전 주소·즐겨찾기가 그대로 열리게 주소는 남김. 쓰지 않는 AboutPage.module.css는 지워도 된다)
function AboutPage() {
  return <Navigate to="/model?view=how" replace />
}

export default AboutPage
