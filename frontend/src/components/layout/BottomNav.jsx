import { Link } from 'react-router-dom'
import { BOTTOM_MENU } from '../../lib/nav.js'
import Icon from '../common/Icon.jsx'
import styles from './BottomNav.module.css'

// 모바일 하단 탭 (시안 Mobile: 리그 · 팀 · 게임 · 모델 · 마이). 760px 이하에서만 보인다
function BottomNav({ activeKey }) {
  return (
    <nav className={styles.bar} aria-label="하단 메뉴">
      {BOTTOM_MENU.map((m) => (
        <Link key={m.key} to={m.to} className={m.key === activeKey ? `${styles.item} ${styles.active}` : styles.item}
          aria-current={m.key === activeKey ? 'page' : undefined}>
          <Icon name={m.icon} size={22} stroke={1.8} />
          <span>{m.label}</span>
        </Link>
      ))}
    </nav>
  )
}

export default BottomNav
