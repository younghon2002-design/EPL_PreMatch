import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/auth.js'
import StateMessage from '../components/common/StateMessage.jsx'
import LoginGate from '../components/common/LoginGate.jsx'
import Icon from '../components/common/Icon.jsx'
import styles from './Account.module.css'

// 마이 (모바일 하단 탭 '마이'): 내 기록 · 알림 설정 · 로그아웃
function MePage() {
  const { user, ready, logout } = useAuth()
  const navigate = useNavigate()
  if (!ready) return <div className="page"><StateMessage kind="loading">불러오는 중이에요</StateMessage></div>
  if (!user) {
    return (
      <div className={`page ${styles.narrow}`}>
        <h1 className="page-title">마이</h1>
        <LoginGate>로그인하면 예측 게임 기록과 알림 설정을 볼 수 있어요</LoginGate>
        <Links admin={false} />
      </div>
    )
  }
  return (
    <div className={`page ${styles.narrow}`}>
      <section className={`panel ${styles.profile}`}>
        <span className={styles.avatar} aria-hidden="true">
          <Icon name="user" size={28} />
        </span>
        <div>
          <h1 className={styles.nick}>{user.nickname} 님</h1>
          {user.email && <p className="muted small">{user.email}</p>}
        </div>
        <button type="button" className="btn btn-sm" onClick={async () => { await logout(); navigate('/') }}>
          로그아웃
        </button>
      </section>
      <Links admin={user.admin} />
    </div>
  )
}

function Links({ admin }) {
  const items = [
    ['/game/me', '내 예측 게임 기록'],
    ['/alerts', '알림 설정'],
    ['/game/ranking', '시즌 랭킹'],
    ['/legal', '고지·정책'],
    ...(admin ? [['/admin', '관리자 화면']] : []),
  ]
  return (
    <ul className={`panel list-plain ${styles.links}`}>
      {items.map(([to, label]) => (
        <li key={to}>
          <Link to={to}>
            {label} <Icon name="chevron" size={16} />
          </Link>
        </li>
      ))}
    </ul>
  )
}

export default MePage
