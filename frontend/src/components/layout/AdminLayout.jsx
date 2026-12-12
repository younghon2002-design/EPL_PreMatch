import { Link, Outlet } from 'react-router-dom'
import ErrorBoundary from '../common/ErrorBoundary.jsx'
import BrandLogo from '../common/BrandLogo.jsx'
import styles from './AdminLayout.module.css'

// 관리자 화면 전용 틀 (시안 Admin). 일반 메뉴·하단 탭 없이 운영 메뉴만
function AdminLayout() {
  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <div className={styles.inner}>
          <Link to="/admin" className={styles.logo}>
            <BrandLogo height={26} /> <small>관리자</small>
          </Link>
          <nav className={styles.nav} aria-label="관리자 메뉴">
            <a href="#status">운영 현황</a>
            <a href="#absences">결장 입력</a>
            <Link to="/">사이트 보기</Link>
          </nav>
        </div>
      </header>
      <main id="main">
        <ErrorBoundary>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  )
}

export default AdminLayout
