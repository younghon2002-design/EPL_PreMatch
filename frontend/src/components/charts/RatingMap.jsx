import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useWidth } from '../../hooks/useWidth.js'
import TeamBadge from '../common/TeamBadge.jsx'
import styles from './Charts.module.css'

const R = 11 // 엠블럼 자리 반지름 (누르는 자리)
const LOGO = 22 // 엠블럼 크기 (테두리 원 없이)
const GAP = 2 // 엠블럼끼리 최소 간격

/**
 * 겹치는 엠블럼 살짝 밀어내기: 중심 사이가 LOGO + GAP보다 가까우면 서로 반씩 밀고, 그림 안에 가둔다.
 * 값이 거의 같은 팀(BHA·BOU 등)만 몇 px 움직이고, 정확한 값은 아래 이름 줄·마우스 올림에 나온다
 */
function spread(points, box) {
  const ps = points.map((p) => ({ ...p }))
  const min = LOGO + GAP
  for (let it = 0; it < 60; it++) {
    let moved = false
    for (let i = 0; i < ps.length; i++) {
      for (let j = i + 1; j < ps.length; j++) {
        const dx = ps[j].x - ps[i].x
        const dy = ps[j].y - ps[i].y
        const d = Math.hypot(dx, dy)
        if (d >= min) continue
        const [ux, uy] = d > 0.01 ? [dx / d, dy / d] : [Math.cos(i + j), Math.sin(i + j)] // 완전히 같은 자리면 정해진 방향으로
        const push = (min - d) / 2
        ps[i].x -= ux * push
        ps[i].y -= uy * push
        ps[j].x += ux * push
        ps[j].y += uy * push
        moved = true
      }
    }
    for (const p of ps) {
      p.x = Math.min(Math.max(p.x, box.x1 + R), box.x2 - R)
      p.y = Math.min(Math.max(p.y, box.y1 + R), box.y2 - R)
    }
    if (!moved) break
  }
  return ps
}

// 공격력 × 수비력 지도. 오른쪽일수록 공격, 위쪽일수록 수비(실점 적음)가 강하다
// 팀마다 엠블럼만 (원 없이, 못 불러오면 약칭 원) (시안 Teams, 11-29)
// 마우스를 올리거나(키보드 포커스) 폰에서 한 번 누르면 아래 줄에 팀 이름·수치, 그 줄이나 엠블럼을 한 번 더 누르면 팀 상세
function RatingMap({ items }) {
  const [ref, W] = useWidth(420)
  const navigate = useNavigate()
  const [broken, setBroken] = useState(() => new Set()) // 엠블럼을 못 불러온 팀 id → 약칭으로
  const [selId, setSelId] = useState(null)
  const pointer = useRef(null) // 지금 누르고 있는 입력 종류 (mouse·touch·pen), 키보드면 null
  const tapped = useRef(null) // 터치로 한 번 누른 팀 (같은 팀을 또 누르면 이동)
  const H = Math.round(Math.min(W, 460) * 0.95)
  const pad = { l: 28, r: 16, t: 16, b: 30 }
  const atts = items.map((t) => t.att)
  const dfns = items.map((t) => t.dfn)
  const [a0, a1] = [Math.min(...atts) - 0.08, Math.max(...atts) + 0.08]
  const [d0, d1] = [Math.min(...dfns) - 0.08, Math.max(...dfns) + 0.08]
  const x = (v) => pad.l + ((v - a0) / (a1 - a0)) * (W - pad.l - pad.r)
  const y = (v) => pad.t + ((v - d0) / (d1 - d0)) * (H - pad.t - pad.b) // 수비력 낮을수록(강할수록) 위
  const midA = atts.reduce((s, v) => s + v, 0) / atts.length
  const midD = dfns.reduce((s, v) => s + v, 0) / dfns.length

  // 20팀이라 그릴 때마다 계산해도 가볍다
  const placed = spread(items.map((t) => ({ id: t.team.id, x: x(t.att), y: y(t.dfn) })), { x1: pad.l, x2: W - pad.r, y1: pad.t, y2: H - pad.b })
  const pos = new Map(placed.map((p) => [p.id, p]))

  const sel = items.find((t) => t.team.id === selId)

  return (
    <figure className={styles.figure} ref={ref}>
      <svg width={W} height={H} className={styles.svg} role="img" aria-label="팀별 공격력과 수비력 지도">
        <rect x={pad.l} y={pad.t} width={W - pad.l - pad.r} height={H - pad.t - pad.b} rx="10" className={styles.plotBg} />
        <line x1={x(midA)} x2={x(midA)} y1={pad.t} y2={H - pad.b} className={styles.diag} />
        <line x1={pad.l} x2={W - pad.r} y1={y(midD)} y2={y(midD)} className={styles.diag} />
        <text x={W - pad.r - 8} y={pad.t + 16} textAnchor="end" className={styles.axisLabel}>공격·수비 모두 강함</text>
        <text x={pad.l + 8} y={H - pad.b - 8} className={styles.axisLabel}>둘 다 약함</text>
        <text x={(W + pad.l) / 2} y={H - 8} textAnchor="middle" className={styles.axisLabel}>공격력 (상대 보정 xG 득점) →</text>
        <text transform={`translate(14 ${(H - pad.b + pad.t) / 2}) rotate(-90)`} textAnchor="middle" className={styles.axisLabel}>
          수비력 (실점 적을수록 위) →
        </text>
        {items.map((t) => {
          const p = pos.get(t.team.id)
          const cx = p.x
          const cy = p.y
          const href = `/teams/${t.team.id}`
          const crest = t.team.crestUrl && !broken.has(t.team.id)
          const label = `${t.team.nameKo} · 공격력 ${t.att.toFixed(2)} · 수비력 ${t.dfn.toFixed(2)}`
          const on = selId === t.team.id
          return (
            <a key={t.team.id} href={href} className={on ? `${styles.dot} ${styles.dotOn}` : styles.dot} aria-label={`${label}, 팀 정보 보기`}
              onPointerDown={(e) => {
                pointer.current = e.pointerType
                // 손을 떼거나(끌어서 다른 곳에서 떼도) 취소되면 비운다. click이 먼저 읽도록 한 박자 늦게 (PR #5 재리뷰: 끌어 놓은 뒤 키보드 포커스)
                const clear = () => {
                  window.removeEventListener('pointerup', clear)
                  window.removeEventListener('pointercancel', clear)
                  setTimeout(() => { pointer.current = null }, 0)
                }
                window.addEventListener('pointerup', clear)
                window.addEventListener('pointercancel', clear)
              }}
              onPointerEnter={(e) => e.pointerType === 'mouse' && setSelId(t.team.id)}
              onFocus={() => pointer.current === null && setSelId(t.team.id)}
              onClick={(e) => {
                e.preventDefault()
                const kind = pointer.current
                pointer.current = null
                // 터치는 첫 번째 누르기에 이름만 보여 주고, 같은 엠블럼을 한 번 더 누르면 이동 (마우스·키보드는 바로 이동)
                if ((kind === 'touch' || kind === 'pen') && tapped.current !== t.team.id) {
                  tapped.current = t.team.id
                  setSelId(t.team.id)
                  return
                }
                navigate(href)
              }}>
              <title>{label}</title>
              {/* 누르기 쉬운 투명한 자리 */}
              <circle cx={cx} cy={cy} r={R + 2} fill="transparent" />
              {crest ? (
                <image href={t.team.crestUrl} x={cx - LOGO / 2} y={cy - LOGO / 2} width={LOGO} height={LOGO} className={styles.crest}
                  preserveAspectRatio="xMidYMid meet" onError={() => setBroken((s) => new Set(s).add(t.team.id))} />
              ) : (
                <>
                  <circle cx={cx} cy={cy} r={R} className={styles.crestBg} />
                  <text x={cx} y={cy + 2.5} textAnchor="middle" className={styles.crestText}>{t.team.tla}</text>
                </>
              )}
            </a>
          )
        })}
      </svg>
      <figcaption className={styles.mapPick} aria-live="polite">
        {sel ? (
          <Link to={`/teams/${sel.team.id}`} className={styles.mapPickLink}>
            <TeamBadge team={sel.team} size={20} />
            <strong>{sel.team.nameKo}</strong>
            <span>공격력 {sel.att.toFixed(2)} · 수비력 {sel.dfn.toFixed(2)}</span>
            <span className={styles.mapPickGo}>팀 정보 →</span>
          </Link>
        ) : (
          <span className="muted">엠블럼에 마우스를 올리거나 누르면 팀 이름이 나옵니다</span>
        )}
      </figcaption>
    </figure>
  )
}

export default RatingMap
