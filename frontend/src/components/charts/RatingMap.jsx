import { useNavigate } from 'react-router-dom'
import { useWidth } from '../../hooks/useWidth.js'
import styles from './Charts.module.css'

// 공격력 × 수비력 지도. 오른쪽일수록 공격, 위쪽일수록 수비(실점 적음)가 강하다. 점을 누르면 팀 상세
function RatingMap({ items }) {
  const [ref, W] = useWidth(420)
  const navigate = useNavigate()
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
          const cx = x(t.att)
          const right = cx > W - 60
          return (
            <g key={t.team.id} className={styles.dot} onClick={() => navigate(`/teams/${t.team.id}`)}>
              <title>{`${t.team.nameKo} · 공격력 ${t.att.toFixed(2)} · 수비력 ${t.dfn.toFixed(2)}`}</title>
              <circle cx={cx} cy={y(t.dfn)} r="7" fill="var(--accent)" stroke="var(--bg)" strokeWidth="2" />
              <text x={right ? cx - 11 : cx + 11} y={y(t.dfn) + 4} textAnchor={right ? 'end' : 'start'} className={styles.dotLabel}>
                {t.team.tla}
              </text>
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

export default RatingMap
