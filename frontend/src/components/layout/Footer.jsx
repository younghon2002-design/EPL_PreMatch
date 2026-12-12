import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { IS_MOCK } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { formatRelative } from '../../lib/time.js'
import BrandLogo from '../common/BrandLogo.jsx'
import styles from './Footer.module.css'

// 하단 고지(PLAN 3절 공통 규칙 + 시안) + 최근 업데이트 시각(/api/meta/freshness)
function Footer() {
  const { data } = useApi((signal) => api.freshness(signal), [])
  // 소스별 마지막 정상 확인 시각 중 가장 최근 값
  const latest = data?.items
    ?.map((i) => i.lastSuccessAt)
    .filter(Boolean)
    .sort()
    .at(-1)

  return (
    <footer className={styles.footer}>
      <div className={styles.inner}>
        <BrandLogo height={26} className={styles.logo} />
        <div className={styles.row}>
          <p className={styles.line}>
            xG 데이터: FiveThirtyEight (CC BY 4.0), API-Football · 경기 일정: football-data.org · 뉴스: BBC Sport · Sky Sports · The Athletic
          </p>
          <p className={styles.links}>
            팀 이름과 로고는 각 구단의 상표입니다 · <Link to="/legal#logo">로고 사용 고지</Link> ·{' '}
            <Link to="/legal#terms">이용약관·개인정보처리방침</Link> · <Link to="/legal#cookies">쿠키 정책</Link> ·{' '}
            <Link to="/legal#feedback">피드백·버그 신고</Link>
          </p>
        </div>
        <p className={styles.line}>
          모든 확률은 참고용 통계이며 베팅 정보가 아닙니다 · 예측 게임 포인트는 실제 돈과 연결되지 않습니다 ·
          비상업 수업 과제이며, 기사와 사진의 권리는 각 언론사에 있습니다 ·{' '}
          {latest ? `최근 업데이트 ${formatRelative(latest)}` : '업데이트 시각 확인 중'}
          {IS_MOCK && <span className={styles.mock}> · 가짜 데이터(mock)</span>}
        </p>
      </div>
    </footer>
  )
}

export default Footer
