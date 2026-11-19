import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'

// 화면이 바뀌면 맨 위로. 주소에 #이 있으면 그 칸으로 스크롤
function ScrollToTop() {
  const { pathname, hash } = useLocation()
  useEffect(() => {
    if (hash) {
      const t = setTimeout(() => document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView({ block: 'start' }), 300)
      return () => clearTimeout(t)
    }
    window.scrollTo(0, 0)
  }, [pathname, hash])
  return null
}

export default ScrollToTop
