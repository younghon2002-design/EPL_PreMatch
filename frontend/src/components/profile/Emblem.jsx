import { useId } from 'react'
import { emblemOf } from '../../lib/cosmetics.js'
import styles from './Profile.module.css'

// 휘장 (시안 12-09): 그라데이션 + 빛 번짐, 비싼 휘장은 빛이 숨 쉬듯 커지고 반짝인다. 구단 로고를 쓰지 않은 자체 디자인
function Emblem({ item, size = 24, label }) {
  const gid = `eg${useId().replace(/:/g, '')}`
  const e = emblemOf(item)
  if (!e) return null
  const [[x1, y1], [x2, y2]] = e.dir
  return (
    <span
      className={`${styles.emb} ${e.pulse ? styles.pulse : ''}`}
      style={{ '--glow': e.glow }}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : 'true'}
    >
      <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
        <defs>
          <linearGradient id={gid} x1={x1} y1={y1} x2={x2} y2={y2}>
            {e.stops.map(([o, c]) => <stop key={o} offset={o} stopColor={c} />)}
          </linearGradient>
        </defs>
        <path d={e.path} fill={`url(#${gid})`} fillRule="evenodd" />
      </svg>
      {e.sparkle && <span className={styles.twinkle2} />}
    </span>
  )
}

export default Emblem
