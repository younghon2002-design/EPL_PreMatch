import { useEffect, useState } from 'react'

/** 입력이 멈춘 뒤 ms만큼 지나면 값을 넘긴다 (서버 검색을 글자마다 부르지 않게). NewsPage 안의 같은 함수와 동작이 같다 */
export function useDebounced(value, ms) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}
