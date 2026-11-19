import { predictionPercents, toOdds } from '../../lib/prob.js'
import styles from './ProbBar.module.css'

// AI 승무패 확률 막대. prediction은 표시용 예측 하나({modelVersion, pHome, pDraw, pAway, predictedAt})
// showOdds는 stage-4 '정할 것 3' 확정 전이라 기본 꺼짐
function ProbBar({ prediction, homeLabel = '홈', awayLabel = '원정', showOdds = false, compact = false }) {
  const pct = predictionPercents(prediction)
  if (!pct) return <p className={styles.empty}>AI 확률 준비 중</p>
  const [h, d, a] = pct
  const odds = showOdds ? [prediction.pHome, prediction.pDraw, prediction.pAway].map((p) => toOdds(p)) : null

  return (
    <div className={compact ? `${styles.wrap} ${styles.compact}` : styles.wrap}>
      <p className="sr-only">
        AI 확률 {homeLabel} 승 {h}%, 무승부 {d}%, {awayLabel} 승 {a}%
      </p>
      <div className={styles.bar} aria-hidden="true">
        <span className={styles.home} style={{ width: `${h}%` }} />
        <span className={styles.draw} style={{ width: `${d}%` }} />
        <span className={styles.away} style={{ width: `${a}%` }} />
      </div>
      <div className={styles.labels} aria-hidden="true">
        <span>
          <span className={styles.name}>{homeLabel}</span> <strong>{h}%</strong>
          {odds && <span className={styles.odds}> {odds[0].toFixed(2)}</span>}
        </span>
        <span>
          <span className={styles.name}>무</span> <strong>{d}%</strong>
          {odds && <span className={styles.odds}> {odds[1].toFixed(2)}</span>}
        </span>
        <span>
          <span className={styles.name}>{awayLabel}</span> <strong>{a}%</strong>
          {odds && <span className={styles.odds}> {odds[2].toFixed(2)}</span>}
        </span>
      </div>
    </div>
  )
}

export default ProbBar
