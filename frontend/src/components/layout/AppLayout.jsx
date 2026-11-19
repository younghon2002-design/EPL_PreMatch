import { Outlet, useLocation } from 'react-router-dom'
import { menuForPath } from '../../lib/nav.js'
import MainNav from './MainNav.jsx'
import SectionHero from './SectionHero.jsx'
import Footer from './Footer.jsx'
import styles from './AppLayout.module.css'

// 모든 화면 공통: 상단 메뉴 → 섹션 헤더(제목 + 하위 탭) → 화면 → 하단 고지
// 경기 상세처럼 자기 헤더가 있는 화면은 섹션 헤더를 숨긴다
const NO_HERO = [/^\/matches\/\d+/, /^\/teams\/\d+/, /^\/players\/\d+/]

function AppLayout() {
  const { pathname } = useLocation()
  const menu = menuForPath(pathname)
  const showHero = menu && !NO_HERO.some((re) => re.test(pathname))

  return (
    <div className={styles.shell}>
      <a className={styles.skip} href="#main">본문으로 건너뛰기</a>
      <MainNav activeKey={menu?.key} />
      {showHero && <SectionHero menu={menu} />}
      <main id="main" className={styles.main}>
        <Outlet />
      </main>
      <Footer />
    </div>
  )
}

export default AppLayout
