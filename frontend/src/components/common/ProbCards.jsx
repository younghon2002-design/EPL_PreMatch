import { predictionPercents, toMultiplier } from '../../lib/prob.js'
import styles from './ProbCards.module.css'

// 승·무·패 확률 세 칸 (+ 예측 게임 보상 배수: 경기 상세). 가장 높은 결과의 칸을 강조한다
function ProbCards({ prediction, homeName, awayName, showMultiplier = true, size = 'lg' }) {
  const pct = predictionPercents(prediction)
  if (!pct) return null
  const probs = [prediction.pHome, prediction.pDraw, prediction.pAway]
  const top = probs.indexOf(Math.max(...probs))
  const items = [
    { key: 'home', label: `${homeName} 승` },
    { key: 'draw', label: '무승부' },
    { key: 'away', label: `${awayName} 승` },
  ]
  return (
    <div className={`${styles.cards} ${styles[size]}`}>
      {items.map((it, i) => (
        <div key={it.key} className={`${styles.card} ${styles[it.key]} ${i === top ? styles.top : ''}`}>
          <span className={styles.label}>{it.label}</span>
          <span className={styles.pct}>{pct[i]}%</span>
          {showMultiplier && <span className={styles.odds}>보상 ×{toMultiplier(probs[i]).toFixed(2)}</span>}
        </div>
      ))}
    </div>
  )
}

export default ProbCards
