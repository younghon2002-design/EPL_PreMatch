import { Navigate } from 'react-router-dom'
import { useSeason } from '../hooks/useSeason.js'
import { resultsPath } from '../lib/rounds.js'
import StateMessage from '../components/common/StateMessage.jsx'

// 리그 › 결과: 12-09에 홈 '일정 · 결과'로 합쳤다 (시안 E). 예전 /results 주소·즐겨찾기는 마지막으로 끝난 라운드의 홈 일정으로 보낸다
// 받는 동안은 불러오는 중, 실패하거나 끝난 라운드가 없으면 /#schedule (오류와 다시 시도는 홈 일정이 보여 준다)
// replace라 뒤로 가기가 /results에 다시 걸리지 않는다
function ResultsPage() {
  const { lastFinished, error, loading } = useSeason()
  if (loading) {
    return (
      <div className="page">
        <StateMessage kind="loading">결과를 불러오는 중입니다</StateMessage>
      </div>
    )
  }
  return <Navigate to={resultsPath(error ? null : lastFinished)} replace />
}

export default ResultsPage
