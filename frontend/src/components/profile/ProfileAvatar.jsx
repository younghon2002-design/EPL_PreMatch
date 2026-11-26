import Icon from '../common/Icon.jsx'
import styles from './Profile.module.css'

// 프로필 사진 자리 + 장착한 테두리 색 (사진 업로드는 없다)
function ProfileAvatar({ frame, size = 96 }) {
  return (
    <span className={styles.avatar} style={{ width: size, height: size, borderColor: frame?.color ?? 'var(--border-strong)' }} aria-hidden="true">
      <span className={styles.avatarInner}>
        <Icon name="user" size={Math.round(size * 0.4)} stroke={1.6} />
      </span>
    </span>
  )
}

export default ProfileAvatar
