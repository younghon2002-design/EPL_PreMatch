import { predictionPercents } from '../../lib/prob.js'
import styles from './ProbBar.module.css'

// 승무패 확률 막대 (홈 파랑 · 무 회색 · 원정 주황)
// variant: 'labels'(아래에 홈 x% 무 y% 원정 z%) · 'bar'(막대만) · 'thick'(상세용 두꺼운 막대)
// highlight: 결과 화면에서 실제 결과만 진하게 (HOME · DRAW · AWAY)
function ProbBar({ prediction, homeLabel = '홈', awayLabel = '원정', variant = 'labels', highlight = null, className = '' }) {
  const pct = predictionPercents(prediction)
  if (!pct) return <p className={styles.empty}>AI 확률 준비 중</p>
  const [h, d, a] = pct
  const dim = (k) => (highlight && highlight !== k ? styles.dim : '')

  return (
    <div className={`${styles.wrap} ${styles[variant] ?? ''} ${className}`}>
      <p className="sr-only">
        AI 확률 {homeLabel} 승 {h}%, 무승부 {d}%, {awayLabel} 승 {a}%
      </p>
      <div className={styles.bar} aria-hidden="true">
        <span className={`${styles.home} ${dim('HOME')}`} style={{ width: `${h}%` }} />
        <span className={`${styles.draw} ${dim('DRAW')}`} style={{ width: `${d}%` }} />
        <span className={`${styles.away} ${dim('AWAY')}`} style={{ width: `${a}%` }} />
      </div>
      {variant === 'labels' && (
        <div className={styles.labels} aria-hidden="true">
          <span>
            {homeLabel} <strong>{h}%</strong>
          </span>
          <span>
            무 <strong>{d}%</strong>
          </span>
          <span>
            {awayLabel} <strong>{a}%</strong>
          </span>
        </div>
      )}
    </div>
  )
}

export default ProbBar
