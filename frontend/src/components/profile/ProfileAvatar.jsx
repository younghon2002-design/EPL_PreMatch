import Icon from '../common/Icon.jsx'
import { ringOf } from '../../lib/cosmetics.js'
import styles from './Profile.module.css'

/**
 * 프로필 사진 자리 + 장착한 테두리 (빛이 도는 링, 시안 12-09). 사진 업로드는 없다.
 * frameOnly: 상점 카드처럼 링만 (가운데 사람 모양 없이). hole: 링 안쪽 색 (놓이는 바탕과 맞춘다)
 */
function ProfileAvatar({ frame, size = 96, frameOnly = false, hole }) {
  const r = ringOf(frame)
  const w = Math.max(4, Math.round(size * 0.055))
  const inset = Math.round(size * 0.095)
  return (
    <span
      className={styles.ring}
      style={{ width: size, height: size, '--g': r.g, '--spd': r.spd, '--w': `${w}px`, ...(hole ? { '--hole': hole } : null) }}
      aria-hidden="true"
    >
      <span className={styles.spin} />
      <span className={styles.hole} />
      {!frameOnly && (
        <span className={styles.face} style={{ inset }}>
          <Icon name="user" size={Math.round(size * 0.38)} stroke={1.6} />
        </span>
      )}
      {r.sparkle && <span className={styles.twinkle} />}
    </span>
  )
}

export default ProfileAvatar
