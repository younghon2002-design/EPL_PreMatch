import { useLayoutEffect, useRef, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import styles from './SubTabs.module.css'

// 섹션 하위 탭. 고른 탭의 밑줄 하나가 다음 탭으로 스프링처럼 미끄러진다 (시안 인터랙션 12-10)
// 섹션이 바뀌면 SectionHero가 새로 그려지고, 밑줄은 가운데서부터 튕기듯 그려진다
function SubTabs({ tabs, label }) {
  const { pathname } = useLocation()
  const nav = useRef(null)
  const [bar, setBar] = useState(null)

  useLayoutEffect(() => {
    const el = nav.current
    if (!el) return undefined
    const measure = () => {
      const on = el.querySelector('a[aria-current="page"]')
      setBar(on ? { x: on.offsetLeft, w: on.offsetWidth } : null)
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return undefined
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [pathname, tabs])

  return (
    <nav ref={nav} aria-label={label} className={bar ? `${styles.tabs} ${styles.ready}` : styles.tabs}>
      {tabs.map((t) => (
        <NavLink key={t.to} to={t.to} end className={({ isActive }) => (isActive ? `${styles.tab} ${styles.active}` : styles.tab)}>
          {t.label}
        </NavLink>
      ))}
      {bar && <span className={styles.bar} aria-hidden="true" style={{ width: bar.w, transform: `translateX(${bar.x}px)` }} />}
    </nav>
  )
}

export default SubTabs
