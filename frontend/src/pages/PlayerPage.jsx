import StateMessage from '../components/common/StateMessage.jsx'

// 선수 페이지는 5단계 (경기별 기록 그래프 포함)
function PlayerPage() {
  return (
    <div className="page">
      <h1 className="page-title">선수</h1>
      <StateMessage>선수 페이지는 5단계에서 만들어요</StateMessage>
    </div>
  )
}

export default PlayerPage
