import { useState } from 'react'
import { playerPhoto } from '../../config/images.js'
import { shortNameKo } from '../../lib/players.js'
import styles from './PlayerAvatar.module.css'

// 선수 얼굴: API-Football 사진을 이름 옆 프로필 크기로만 쓴다. 없거나 못 불러오면 이니셜 (config/images.js)
// 이니셜: 한글은 피치 짧은 이름(성, lib/players.js shortNameKo)의 앞 두 글자, 영어는 단어 첫 글자 두 개
function initials(name = '') {
  const plain = name.replace(/[[\]]/g, '').trim()
  const num = /^선수\s*(\d+)$/.exec(plain) // 샘플 자리 표시 '[선수 3]' → 3
  if (num) return num[1]
  const words = plain.split(/\s+/).filter(Boolean)
  if (!words.length) return '?'
  if (/^[가-힣]/.test(words[0])) return shortNameKo(plain).replace(/\s+/g, '').slice(0, 2)
  return words.slice(0, 2).map((w) => w[0].toUpperCase()).join('')
}

// size를 null로 주면 크기는 className 쪽 CSS가 정한다 (피치 원판 안처럼)
function PlayerAvatar({ player, size = 32, className = '' }) {
  const [broken, setBroken] = useState(false)
  const src = broken ? null : playerPhoto(player)
  const box = size ? { width: size, height: size, fontSize: Math.round(size * 0.38) } : undefined
  if (src) {
    return <img className={`${styles.avatar} ${className}`} style={box} src={src} alt="" loading="lazy" onError={() => setBroken(true)} />
  }
  return (
    <span className={`${styles.avatar} ${styles.initials} ${className}`} style={box} aria-hidden="true">
      {initials(player?.name ?? player?.nameKo ?? player?.webName)}
    </span>
  )
}

export default PlayerAvatar
