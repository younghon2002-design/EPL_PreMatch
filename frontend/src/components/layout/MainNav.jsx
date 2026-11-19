import { Link } from 'react-router-dom'
import { MAIN_MENU } from '../../lib/nav.js'
import styles from './MainNav.module.css'

function MainNav({ activeKey }) {
  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <Link to="/" className={styles.logo} aria-label="EPLPLUS 홈">
          <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
            <rect x="1" y="1" width="26" height="26" rx="7" fill="none" stroke="currentColor" strokeWidth="2" />
            <path d="M7 19 L12 12 L16 16 L21 8" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className={styles.wordmark}>
            EPL<span className={styles.plus}>PLUS</span>
          </span>
        </Link>
        <nav aria-label="주 메뉴" className={styles.nav}>
          {MAIN_MENU.map((m) => (
            <Link
              key={m.key}
              to={m.to}
              className={m.key === activeKey ? `${styles.item} ${styles.active}` : styles.item}
              aria-current={m.key === activeKey ? 'page' : undefined}
            >
              {m.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  )
}

export default MainNav
