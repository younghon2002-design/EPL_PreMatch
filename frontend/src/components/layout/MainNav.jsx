import { Link, useNavigate } from 'react-router-dom'
import { MAIN_MENU } from '../../lib/nav.js'
import { useAuth } from '../../context/auth.js'
import { api } from '../../api/endpoints.js'
import { useApi } from '../../hooks/useApi.js'
import { fmtP } from '../../lib/points.js'
import Icon from '../common/Icon.jsx'
import styles from './MainNav.module.css'

function MainNav({ activeKey, onSearch }) {
  const { user, walletVersion } = useAuth()
  const navigate = useNavigate()
  const wallet = useApi((signal) => (user ? api.wallet(signal) : Promise.resolve(null)), [user?.nickname, walletVersion])
  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <Link to="/" className={styles.logo} aria-label="EPLPLUS 홈">
          <Icon name="logo" size={28} stroke={1.8} />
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
        <div className={styles.right}>
          <button type="button" className={styles.iconBtn} aria-label="팀 검색" onClick={onSearch}>
            <Icon name="search" size={20} />
          </button>
          {user && wallet.data && (
            <Link to="/me" className={styles.points} aria-label={`보유 포인트 ${fmtP(wallet.data.balance)}, 마이페이지로`}>
              {fmtP(wallet.data.balance)}
            </Link>
          )}
          {user ? (
            <button type="button" className={`${styles.account} ${styles.user}`} onClick={() => navigate('/me')}>
              {user.nickname} 님
            </button>
          ) : (
            <Link to="/login" className={styles.account}>
              시작하기
            </Link>
          )}
        </div>
      </div>
    </header>
  )
}

export default MainNav
