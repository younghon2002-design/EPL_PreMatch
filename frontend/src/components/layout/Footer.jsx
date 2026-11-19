import { api } from '../../api/endpoints.js'
import { IS_MOCK } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { formatRelative } from '../../lib/time.js'
import styles from './Footer.module.css'

// 하단 고지(PLAN 3절 공통 규칙) + 최근 업데이트 시각(/api/meta/freshness)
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
        <p className={styles.line}>
          {latest ? `최근 업데이트 ${formatRelative(latest)}` : '업데이트 시각을 확인하는 중이에요'}
          {IS_MOCK && <span className={styles.mock}> · 가짜 데이터(mock)</span>}
        </p>
        <p className={styles.line}>
          AI 확률은 참고용 통계이며 베팅 정보가 아니에요. 비상업 학습 목적의 수업 프로젝트예요.
        </p>
        <p className={styles.line}>
          데이터 출처: football-data.org · API-Football · Fantasy Premier League · FiveThirtyEight(CC BY 4.0) · BBC · Sky Sports · The Athletic. 팀 이름과 엠블럼은 각 구단의 상표예요.
        </p>
      </div>
    </footer>
  )
}

export default Footer
