import { useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { ME_PATHS, menuForPath } from '../../lib/nav.js'
import MainNav from './MainNav.jsx'
import SectionHero from './SectionHero.jsx'
import BottomNav from './BottomNav.jsx'
import Footer from './Footer.jsx'
import SearchDialog from './SearchDialog.jsx'
import ErrorBoundary from '../common/ErrorBoundary.jsx'
import styles from './AppLayout.module.css'

// 모든 화면 공통: 상단 메뉴 → 섹션 헤더(제목 + 하위 탭) → 화면 → 하단 고지 (+ 모바일 하단 탭)
// 경기 상세처럼 자기 헤더가 있는 화면은 섹션 헤더를 숨긴다
const NO_HERO = [/^\/matches\/\d+/, /^\/teams\/\d+/, /^\/players\/\d+/]

function AppLayout() {
  const { pathname } = useLocation()
  const [searching, setSearching] = useState(false)
  const menu = menuForPath(pathname)
  const showHero = menu && !NO_HERO.some((re) => re.test(pathname))
  const bottomKey = ME_PATHS.some((p) => pathname.startsWith(p)) ? 'me' : menu?.key

  return (
    <div className={styles.shell}>
      <a className={styles.skip} href="#main">본문으로 건너뛰기</a>
      <MainNav activeKey={menu?.key} onSearch={() => setSearching(true)} />
      {showHero && <SectionHero menu={menu} />}
      <main id="main" className={styles.main}>
        <ErrorBoundary key={pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
      <Footer />
      <BottomNav activeKey={bottomKey} />
      {searching && <SearchDialog onClose={() => setSearching(false)} />}
    </div>
  )
}

export default AppLayout
