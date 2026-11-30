import { Link } from 'react-router-dom'
import StateMessage from '../components/common/StateMessage.jsx'

function NotFoundPage() {
  return (
    <div className="page">
      <h1 className="page-title">페이지를 찾을 수 없습니다</h1>
      <StateMessage>
        주소를 다시 확인해 주세요. <Link to="/">홈으로 가기</Link>
      </StateMessage>
    </div>
  )
}

export default NotFoundPage
