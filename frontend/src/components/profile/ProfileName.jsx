import Emblem from './Emblem.jsx'
import styles from './Profile.module.css'

// 휘장 + 닉네임(장착한 색) + 칭호
function ProfileName({ nickname, equipped = {}, size = 'lg' }) {
  return (
    <span className={`${styles.name} ${styles[size]}`}>
      {equipped.emblem && <Emblem item={equipped.emblem} size={size === 'lg' ? 28 : 20} label={`휘장: ${equipped.emblem.name}`} />}
      <span className={styles.nick} style={equipped.name ? { color: equipped.name.color } : undefined}>
        {nickname}
      </span>
      {equipped.title && <span className={styles.title}>{equipped.title.name}</span>}
    </span>
  )
}

export default ProfileName
