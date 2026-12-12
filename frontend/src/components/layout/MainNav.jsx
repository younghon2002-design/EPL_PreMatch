import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { MAIN_MENU } from '../../lib/nav.js'
import { useAuth } from '../../context/auth.js'
import { api } from '../../api/endpoints.js'
import { useApi } from '../../hooks/useApi.js'
import { fmtP } from '../../lib/points.js'
import Icon from '../common/Icon.jsx'
import BrandLogo from '../common/BrandLogo.jsx'
import styles from './MainNav.module.css'

function MainNav({ activeKey, onSearch }) {
  const { user, walletVersion } = useAuth()
  const wallet = useApi((signal) => (user ? api.wallet(signal) : Promise.resolve(null)), [user?.nickname, walletVersion])
  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <Link to="/" className={styles.logo} aria-label="EPLPLUS 홈">
          {/* 높이 30: 이미지 위아래 투명 여백을 빼면 그림이 28px로 예전 아이콘 높이와 같다 */}
          <BrandLogo height={30} className={styles.logoImg} />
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
            <ProfileMenu user={user} />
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

/**
 * 프로필 메뉴 (12-10 시안): 닉네임을 누르면 작은 메뉴가 열린다 → 마이페이지 · 로그아웃.
 * 서버 프로필은 로그아웃하면 복구 코드로만 돌아올 수 있어서 마이페이지와 같은 확인을 한 번 거친다.
 * 바깥을 누르거나 Esc, 다른 화면으로 가면 닫힌다
 */
function ProfileMenu({ user }) {
  const { logout } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const box = useRef(null)
  const btn = useRef(null)

  useEffect(() => {
    setOpen(false)
  }, [pathname])

  useEffect(() => {
    if (!open) {
      setConfirm(false)
      return undefined
    }
    const onDown = (e) => {
      if (!box.current?.contains(e.target)) setOpen(false)
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setOpen(false)
        btn.current?.focus()
      }
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const doLogout = async () => {
    setOpen(false)
    await logout()
    navigate('/login')
  }

  return (
    <div className={styles.menuWrap} ref={box}>
      <button
        ref={btn}
        type="button"
        className={`${styles.account} ${styles.user}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {user.nickname} 님
        <Icon name="chevron" size={14} className={open ? `${styles.caret} ${styles.caretUp}` : styles.caret} />
      </button>
      {open && (
        <div className={`${styles.menu} fx-pop`} role="menu" aria-label="내 계정">
          <Link to="/me" role="menuitem" className={styles.menuItem}>마이페이지</Link>
          <span className={styles.menuSep} aria-hidden="true" />
          {confirm ? (
            <div className={styles.menuConfirm}>
              <p>로그아웃하면 <strong>복구 코드로만</strong> 이 프로필에 다시 들어올 수 있습니다.</p>
              <div className={styles.menuBtns}>
                <button type="button" className="btn btn-sm" onClick={doLogout}>로그아웃</button>
                <button type="button" className="btn btn-sm" onClick={() => setConfirm(false)}>취소</button>
              </div>
            </div>
          ) : (
            <button
              type="button"
              role="menuitem"
              className={`${styles.menuItem} ${styles.menuMuted}`}
              onClick={() => (user.storage === 'server' ? setConfirm(true) : doLogout())}
            >
              로그아웃
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export default MainNav
