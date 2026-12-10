import { useLayoutEffect, useRef, useState } from 'react'

// 여러 개 중 하나 고르기 (aria-pressed 버튼 묶음)
// 고른 칸 뒤의 흰 알약이 스프링처럼 옆 칸으로 미끄러진다 (시안 인터랙션 12-10)
function Segmented({ options, value, onChange, label }) {
  const box = useRef(null)
  const [pill, setPill] = useState(null)

  useLayoutEffect(() => {
    const el = box.current
    if (!el) return undefined
    const measure = () => {
      const on = el.querySelector('button[aria-pressed="true"]')
      setPill(on ? { x: on.offsetLeft, w: on.offsetWidth } : null)
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return undefined
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [value, options])

  return (
    <div ref={box} className={pill ? 'seg seg-ready' : 'seg'} role="group" aria-label={label}>
      {pill && <span className="seg-pill" aria-hidden="true" style={{ width: pill.w, transform: `translateX(${pill.x}px)` }} />}
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export default Segmented
