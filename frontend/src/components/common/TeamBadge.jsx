import { useState } from 'react'
import styles from './TeamBadge.module.css'

// 팀 엠블럼. API 팀 요약의 crestUrl을 쓰고, 못 불러오면 약칭(tla) 원으로 바꾼다
// 엠블럼은 장식이라 alt를 비운다 (팀 이름은 옆에 글자로 있음)
function TeamBadge({ team, size = 28 }) {
  const [broken, setBroken] = useState(false)
  const box = { width: size, height: size }
  if (!team?.crestUrl || broken) {
    return (
      <span className={styles.fallback} style={{ ...box, fontSize: Math.max(8, Math.round(size * 0.32)) }} aria-hidden="true">
        {team?.tla ?? ''}
      </span>
    )
  }
  return <img className={styles.crest} style={box} src={team.crestUrl} alt="" loading="lazy" onError={() => setBroken(true)} />
}

export default TeamBadge
