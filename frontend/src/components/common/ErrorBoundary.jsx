import { Component } from 'react'

// 렌더 오류가 나도 앱 전체가 빈 화면이 되지 않게 안내와 홈 링크를 보여 준다
// - AppLayout: 화면(Outlet)마다 감싸서 상단 메뉴·하단 탭은 남긴다. key={주소}라 다른 화면으로 가면 다시 그린다
// - main.jsx: 레이아웃까지 죽는 경우를 위한 마지막 그물
// 홈 링크는 라우터 밖에서도 쓰이도록 <a href>로 둔다 (새로 불러와 상태도 초기화)
class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('[화면 오류]', error, info?.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="page">
        <div className="panel" role="alert" style={{ display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
          <h1 className="panel-title" style={{ fontSize: 20 }}>이 화면을 보여 주지 못했습니다</h1>
          <p className="note">
            데이터 모양이 예상과 달라 화면을 그리다 멈췄습니다. 다른 화면은 그대로 쓸 수 있습니다. 계속되면 하단의 피드백·버그 신고로 알려 주세요.
          </p>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn" onClick={() => this.setState({ error: null })}>
              다시 시도
            </button>
            <a href="/" className="btn btn-primary">
              홈으로
            </a>
          </div>
        </div>
      </div>
    )
  }
}

export default ErrorBoundary
