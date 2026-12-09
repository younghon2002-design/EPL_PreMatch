import Emblem from './Emblem.jsx'
import { nickOf, titleOf } from '../../lib/cosmetics.js'
import styles from './Profile.module.css'

/** 칭호 칩: 그라데이션 + 빛이 지나간다 (시안 12-09) */
export function TitleChip({ item, large = false }) {
  const t = titleOf(item)
  if (!t) return null
  return (
    <span
      className={`${styles.title} ${large ? styles.titleLg : ''} ${t.spd === '0s' ? styles.plain : ''}`}
      style={{ '--g': t.g, '--c': t.c, '--spd': t.spd }}
    >
      {item.name}
      {t.sparkle && <span className={styles.twinkle2} aria-hidden="true" />}
    </span>
  )
}

/** 닉네임 (장착한 색이면 글자 그라데이션이 흐른다) */
export function Nick({ item, children, className = '' }) {
  const g = nickOf(item)
  return (
    <span className={`${styles.nick} ${g ? styles.flow : ''} ${className}`} style={g ? { '--g': g } : undefined}>
      {children}
    </span>
  )
}

// 휘장 + 닉네임(장착한 색) + 칭호
function ProfileName({ nickname, equipped = {}, size = 'lg' }) {
  return (
    <span className={`${styles.name} ${styles[size]}`}>
      {equipped.emblem && <Emblem item={equipped.emblem} size={size === 'lg' ? 30 : 24} label={`장착한 휘장: ${equipped.emblem.name}`} />}
      <Nick item={equipped.name}>{nickname}</Nick>
      {equipped.title && <TitleChip item={equipped.title} />}
    </span>
  )
}

export default ProfileName
