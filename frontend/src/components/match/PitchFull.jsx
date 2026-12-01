import { Token } from './Pitch.jsx'
import styles from './PitchFull.module.css'

// 두 팀 선발을 피치 하나에 같이 그린다 (라인업 '한눈에', 12-01).
// 넓은 화면: 가로 피치. 홈은 왼쪽 골문에서 오른쪽으로, 원정은 오른쪽 골문에서 왼쪽으로 공격
// 좁은 화면(760px 이하): 세로 피치. 원정이 위, 홈이 아래 (줄 방향은 CSS가 바꾼다)
// home·away: { rows, label } (rows는 Pitch와 같은 모양: 골키퍼 줄부터, 줄 안은 그 팀의 왼쪽부터) 또는 null
function PitchFull({ home, away, onPick }) {
  return (
    <div className={styles.pitch}>
      <span className={styles.mid} aria-hidden="true" />
      <span className={styles.circle} aria-hidden="true" />
      <span className={`${styles.box} ${styles.boxHome}`} aria-hidden="true" />
      <span className={`${styles.box} ${styles.boxAway}`} aria-hidden="true" />
      <Half side={home} className={styles.home} onPick={onPick} />
      <Half side={away} className={styles.away} onPick={onPick} />
    </div>
  )
}

function Half({ side, className, onPick }) {
  if (!side) {
    return (
      <div className={`${styles.half} ${className} ${styles.empty}`}>
        <p className="small muted">아직 이 팀 라인업이 없습니다</p>
      </div>
    )
  }
  return (
    <div className={`${styles.half} ${className}`} role="group" aria-label={side.label}>
      {side.rows.map((row, i) => (
        <div key={i} className={styles.line}>
          {row.map((s) => (
            <Token key={s.key} slot={s} onPick={onPick} />
          ))}
        </div>
      ))}
    </div>
  )
}

export default PitchFull
