import { predictionPercents, toMultiplier } from '../../lib/prob.js'
import { GAME_SERVER } from '../../api/local/index.js'
import styles from './ProbCards.module.css'

// 승·무·패 확률 세 칸 (+ 예측 게임 보상 배수: 경기 상세). 가장 높은 결과의 칸을 강조한다
// 보상 배수: C1은 화면에서 1 ÷ (확률 × 1.05), C2(VITE_GAME_SERVER=on)는 서버가 준 prediction.multiplier만 쓴다 (없으면 숨김)
function multipliers(prediction, probs) {
  if (!GAME_SERVER) return probs.map((p) => toMultiplier(p))
  const m = prediction.multiplier
  return m ? [m.home, m.draw, m.away] : null
}

// homeIcon·awayIcon: 이름 앞에 붙일 엠블럼 (가상 매치업)
function ProbCards({ prediction, homeName, awayName, homeIcon, awayIcon, showMultiplier = true, size = 'lg' }) {
  const pct = predictionPercents(prediction)
  if (!pct) return null
  const probs = [prediction.pHome, prediction.pDraw, prediction.pAway]
  const top = probs.indexOf(Math.max(...probs))
  const mult = showMultiplier ? multipliers(prediction, probs) : null
  const items = [
    { key: 'home', label: `${homeName} 승`, icon: homeIcon },
    { key: 'draw', label: '무승부' },
    { key: 'away', label: `${awayName} 승`, icon: awayIcon },
  ]
  return (
    <div className={`${styles.cards} ${styles[size]}`}>
      {items.map((it, i) => (
        <div key={it.key} className={`${styles.card} ${styles[it.key]} ${i === top ? styles.top : ''}`}>
          <span className={it.icon ? `${styles.label} ${styles.withIcon}` : styles.label}>{it.icon}{it.label}</span>
          <span className={styles.pct}>{pct[i]}%</span>
          {mult?.[i] && <span className={styles.odds}>보상 ×{Number(mult[i]).toFixed(2)}</span>}
        </div>
      ))}
    </div>
  )
}

export default ProbCards
