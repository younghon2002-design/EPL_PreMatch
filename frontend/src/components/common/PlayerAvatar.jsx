import { useState } from 'react'
import { playerPhoto } from '../../config/images.js'
import styles from './PlayerAvatar.module.css'

// 선수 얼굴: API-Football 사진을 이름 옆 프로필 크기로만 쓴다. 없거나 못 불러오면 이니셜 (config/images.js)
function initials(name = '') {
  const words = name.replace(/[[\]]/g, '').trim().split(/\s+/).filter(Boolean)
  if (!words.length) return '?'
  if (/^[가-힣]/.test(words[0])) return words[0].slice(0, 2)
  return words.slice(0, 2).map((w) => w[0].toUpperCase()).join('')
}

function PlayerAvatar({ player, size = 32 }) {
  const [broken, setBroken] = useState(false)
  const src = broken ? null : playerPhoto(player)
  const box = { width: size, height: size, fontSize: Math.round(size * 0.38) }
  if (src) {
    return <img className={styles.avatar} style={box} src={src} alt="" loading="lazy" onError={() => setBroken(true)} />
  }
  return (
    <span className={`${styles.avatar} ${styles.initials}`} style={box} aria-hidden="true">
      {initials(player?.name)}
    </span>
  )
}

export default PlayerAvatar
