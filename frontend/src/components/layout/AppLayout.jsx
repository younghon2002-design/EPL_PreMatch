import { useRef, useState } from 'react'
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

/** 섹션 하위 탭에서 지금 주소의 순서 (없으면 -1) */
function tabIndex(menu, pathname) {
  return menu ? menu.tabs.findIndex((t) => t.to === pathname) : -1
}

/**
 * 화면 전환 효과 (시안 12-10): 같은 섹션의 오른쪽 탭이면 오른쪽에서, 왼쪽 탭이면 왼쪽에서 들어오고,
 * 다른 섹션·상세 화면이면 살짝 떠오른다. 처음 열 때와 같은 주소에서는 움직이지 않는다.
 * 뒤로가기도 탭 순서로 비교하므로 방향이 저절로 반대가 된다
 */
function useEnterClass(menu, pathname) {
  const last = useRef({ path: null, key: null, idx: -1, cls: '' })
  if (last.current.path !== pathname) {
    const prev = last.current
    const idx = tabIndex(menu, pathname)
    let cls = ''
    if (prev.path !== null) {
      if (prev.key && prev.key === menu?.key && prev.idx >= 0 && idx >= 0 && prev.idx !== idx) cls = idx > prev.idx ? 'fx-in-r' : 'fx-in-l'
      else cls = 'fx-rise'
    }
    last.current = { path: pathname, key: menu?.key ?? null, idx, cls }
  }
  return last.current.cls
}

function AppLayout() {
  const { pathname } = useLocation()
  const [searching, setSearching] = useState(false)
  const menu = menuForPath(pathname)
  const showHero = menu && !NO_HERO.some((re) => re.test(pathname))
  const bottomKey = ME_PATHS.some((p) => pathname.startsWith(p)) ? 'me' : menu?.key
  const enter = useEnterClass(menu, pathname)

  return (
    <div className={styles.shell}>
      <a className={styles.skip} href="#main">본문으로 건너뛰기</a>
      <MainNav activeKey={menu?.key} onSearch={() => setSearching(true)} />
      {showHero && <SectionHero key={menu.key} menu={menu} />}
      <main id="main" className={styles.main}>
        <div key={pathname} className={enter || undefined}>
          <ErrorBoundary>
            <Outlet />
          </ErrorBoundary>
        </div>
      </main>
      <Footer />
      <BottomNav activeKey={bottomKey} />
      {searching && <SearchDialog onClose={() => setSearching(false)} />}
    </div>
  )
}

export default AppLayout
