import { useMemo, useState } from 'react'
import { useWidth } from '../../hooks/useWidth.js'
import { MODEL_NAME } from '../../lib/model.js'
import styles from './ModelCharts.module.css'

/** 숫자면 소수 d자리, 아니면 '—' */
const fx = (v, d) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : '—')
const isNum = (v) => typeof v === 'number' && Number.isFinite(v)

// 모델 화면 그래프 (12-10 시안 '모델'): 누르면 그 값을 한 줄로 알려 준다. 어려운 말 대신 쉬운 이름을 쓴다
const SERIES = [
  { key: 'model', name: MODEL_NAME, color: 'var(--accent)', width: 3.5, fixed: true },
  { key: 'elo', name: '전력 점수', color: 'var(--prob-away)', width: 2.5 },
  { key: 'odds', name: '배당 회사', color: 'var(--text-muted)', width: 2.5, dash: '6 5' },
]

/**
 * 시즌 동안의 예측 오차 (라운드별 누적 log loss, 낮을수록 정확).
 * 라운드를 누르거나(←/→ 키) 고르면 그 시점의 값과 가장 정확한 방식을 한 줄로. 비교선은 버튼으로 켜고 끈다
 */
export function ErrorChart({ cumulative }) {
  const [ref, W] = useWidth(640)
  const last = cumulative.length - 1
  const [sel, setSel] = useState(last)
  const [hidden, setHidden] = useState({})
  const series = SERIES.filter((s) => cumulative.some((c) => isNum(c[s.key])))
  const shown = series.filter((s) => !hidden[s.key])
  const at = Math.min(sel, last)

  const H = 250
  const L = 46
  const R = 12
  const T = 14
  const B = 30
  const values = cumulative.flatMap((c) => shown.map((s) => c[s.key]).filter(isNum))
  // 눈금은 0.01의 배수로 4~5칸 (1.02 · 1.04 …처럼 읽기 쉽게)
  const tick = Math.max(0.01, Math.ceil(((Math.max(...values) - Math.min(...values)) / 4) * 100) / 100)
  const lo = Math.floor(Math.min(...values) / tick) * tick
  const hi = Math.ceil(Math.max(...values) / tick) * tick
  const ticks = []
  for (let v = lo; v <= hi + 1e-9; v += tick) ticks.push(v)
  const x = (i) => L + (last === 0 ? (W - L - R) / 2 : (i * (W - L - R)) / last)
  const y = (v) => T + ((hi - v) / (hi - lo || 1)) * (H - T - B)
  const step = (W - L - R) / Math.max(1, last)
  const every = Math.max(1, Math.ceil(36 / step)) // 라운드 글자가 겹치지 않게 건너뛰기

  const row = cumulative[at]
  const now = shown.map((s) => ({ ...s, v: row[s.key] })).filter((s) => isNum(s.v))
  const best = now.length > 1 ? now.reduce((a, b) => (b.v < a.v ? b : a)) : null

  const onKey = (e) => {
    if (e.key === 'ArrowRight') setSel((i) => Math.min(last, i + 1))
    else if (e.key === 'ArrowLeft') setSel((i) => Math.max(0, i - 1))
    else return
    e.preventDefault()
  }

  return (
    <div className={styles.chart}>
      <div className={styles.legend} role="group" aria-label="비교할 방식">
        {series.map((s) => {
          const on = !hidden[s.key]
          return (
            <button
              key={s.key}
              type="button"
              aria-pressed={on}
              disabled={s.fixed}
              className={styles.legendBtn}
              onClick={() => setHidden((h) => ({ ...h, [s.key]: on }))}
            >
              <span aria-hidden="true" className={styles.swatch} style={{ background: s.color }} />
              {s.name}
            </button>
          )
        })}
      </div>
      <p className={styles.readout} aria-live="polite">
        <strong>{row.round}라운드까지</strong> · {now.map((s) => `${s.name} ${fx(s.v, 3)}`).join(' · ')}
        {best ? ` → 가장 정확: ${best.name}` : ''}
      </p>
      <div ref={ref} className={styles.svgBox}>
        <svg
          width={W}
          height={H}
          role="img"
          aria-label={`라운드별 예측 오차. 왼쪽·오른쪽 화살표로 라운드를 고릅니다. 지금 ${row.round}라운드`}
          tabIndex={0}
          onKeyDown={onKey}
          className={styles.svg}
        >
          {ticks.map((t) => (
            <g key={t}>
              <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--surface-3)" />
              <text x={0} y={y(t) + 4} fontSize="11" fill="var(--text-muted)">{t.toFixed(2)}</text>
            </g>
          ))}
          <line x1={x(at)} x2={x(at)} y1={T - 4} y2={H - B + 4} stroke="var(--border-strong)" strokeWidth="1.5" />
          {[...shown].reverse().map((s) => (
            <polyline
              key={s.key}
              points={cumulative.map((c, i) => (isNum(c[s.key]) ? `${x(i)},${y(c[s.key])}` : null)).filter(Boolean).join(' ')}
              fill="none"
              stroke={s.color}
              strokeWidth={s.width}
              strokeDasharray={s.dash}
              strokeLinejoin="round"
            />
          ))}
          {now.map((s) => (
            <circle key={s.key} cx={x(at)} cy={y(s.v)} r={s.fixed ? 6 : 5} fill={s.fixed ? s.color : 'var(--surface)'} stroke={s.fixed ? 'var(--surface)' : s.color} strokeWidth="2.5" />
          ))}
          {cumulative.map((c, i) => (
            <g key={c.round}>
              {(i % every === 0 || i === at) && (
                <text x={x(i)} y={H - 8} fontSize="11" textAnchor="middle" fontWeight={i === at ? 800 : 400} fill={i === at ? 'var(--text)' : 'var(--text-muted)'}>
                  {c.round}R
                </text>
              )}
              <rect x={x(i) - step / 2} y={0} width={Math.max(step, 8)} height={H} fill="transparent" className={styles.hit} onClick={() => setSel(i)}>
                <title>{c.round}라운드 보기</title>
              </rect>
            </g>
          ))}
        </svg>
      </div>
    </div>
  )
}

/**
 * '70%라고 한 일, 정말 70% 일어났을까?': 예측 확률 구간마다 실제로 일어난 비율(막대)과 예측한 확률(검은 선).
 * 막대를 누르면 그 구간을 한 줄로. 결과는 경기마다 홈승·무·원정승 3개씩 센다
 */
export function CalibrationBars({ bins }) {
  const [ref, W0] = useWidth(340)
  const W = Math.max(260, W0)
  const list = useMemo(() => [...bins].sort((a, b) => a.from - b.from), [bins])
  const start = useMemo(() => {
    const i = list.findIndex((b) => b.from >= 0.6 - 1e-9 && b.from < 0.7)
    if (i >= 0) return i
    return list.reduce((m, b, k) => (b.n > list[m].n ? k : m), 0)
  }, [list])
  const [sel, setSel] = useState(start)
  const at = Math.min(sel, list.length - 1)
  const H = 200
  const B = 6
  const top = Math.max(0.8, ...list.map((b) => Math.max(b.actual, b.predicted)))
  const max = Math.ceil(top * 10) / 10
  const gap = 8
  const bw = (W - gap * (list.length - 1)) / list.length
  const y = (v) => (H - B) - (v / max) * (H - B - 8)
  const b = list[at]
  const pct = (v) => Math.round(v * 100)

  return (
    <div className={styles.chart}>
      <p className={styles.readout} aria-live="polite">
        모델이 {pct(b.from)}~{pct(b.to)}%로 본 결과 {b.n}개 → 실제로 {pct(b.actual)}% 일어났습니다
      </p>
      <div ref={ref} className={styles.svgBox}>
        <svg width={W} height={H} role="img" aria-label="예측 확률 구간별 실제로 일어난 비율" className={styles.svg}>
          <line x1={0} x2={W} y1={H - B} y2={H - B} stroke="var(--border-strong)" />
          {list.map((d, i) => {
            const x0 = i * (bw + gap)
            const on = i === at
            return (
              <g key={d.from}>
                <rect x={x0} y={y(d.actual)} width={bw} height={Math.max(2, H - B - y(d.actual))} rx="5" fill={on ? 'var(--accent)' : 'var(--accent-border)'} />
                <line x1={x0 - 3} x2={x0 + bw + 3} y1={y(d.predicted)} y2={y(d.predicted)} stroke="var(--text)" strokeWidth="2.5" strokeLinecap="round" />
                <rect x={x0 - gap / 2} y={0} width={bw + gap} height={H} fill="transparent" className={styles.hit} onClick={() => setSel(i)}>
                  <title>{pct(d.from)}~{pct(d.to)}% 구간 보기</title>
                </rect>
              </g>
            )
          })}
        </svg>
      </div>
      <div className={styles.pick} role="group" aria-label="확률 구간 고르기">
        {list.map((d, i) => (
          <button key={d.from} type="button" aria-pressed={i === at} onClick={() => setSel(i)}>
            {pct(d.from)}~{pct(d.to)}%
          </button>
        ))}
      </div>
    </div>
  )
}

/** 시험 결과 막대: 짧을수록 정확. 값이 없는 방식은 뺀다 */
export function TestBars({ rows }) {
  const vals = rows.filter((r) => isNum(r.v))
  if (vals.length === 0) return null
  const lo = Math.min(...vals.map((r) => r.v)) - 0.08
  const hi = Math.max(...vals.map((r) => r.v)) + 0.02
  return (
    <ul className={`list-plain ${styles.bars}`}>
      {vals.map((r) => (
        <li key={r.name} className={r.main ? styles.barMain : undefined}>
          <span className={styles.barName}>{r.name}</span>
          <span className={styles.barTrack}>
            <span className={styles.barFill} style={{ width: `${Math.max(4, ((r.v - lo) / (hi - lo)) * 100)}%`, background: r.color }} />
          </span>
          <span className={styles.barVal}>{fx(r.v, 3)}</span>
        </li>
      ))}
    </ul>
  )
}

const fact = [1, 1, 2, 6, 24, 120, 720, 5040, 40320, 362880, 3628800]
const pois = (l, k) => (Math.exp(-l) * l ** k) / fact[k]

/**
 * 직접 눌러 보기: 두 팀 예상 골 수를 바꾸면 승무패 확률과 스코어 확률표가 바뀐다.
 * 칸을 누르면 그 스코어 확률, 승·무·패 막대를 누르면 해당 스코어만 진하게
 */
export function ScoreDemo() {
  const [hg, setHg] = useState(1.2)
  const [ag, setAg] = useState(1.6)
  const [pick, setPick] = useState(null)
  const [cell, setCell] = useState(null)

  let pH = 0
  let pD = 0
  let pA = 0
  let top = [0, 0, 0]
  for (let h = 0; h <= 10; h++) {
    for (let a = 0; a <= 10; a++) {
      const p = pois(hg, h) * pois(ag, a)
      if (h > a) pH += p
      else if (h === a) pD += p
      else pA += p
      if (p > top[2]) top = [h, a, p]
    }
  }
  const at = cell ?? [top[0], top[1]]
  const inPick = (h, a) => !pick || (pick === 'home' && h > a) || (pick === 'draw' && h === a) || (pick === 'away' && h < a)
  const bump = (set, v, d) => {
    set(Math.min(3, Math.max(0.4, Math.round((v + d) * 10) / 10)))
    setCell(null)
  }
  const outcomes = [
    ['home', '홈 승', pH, 'var(--prob-home)'],
    ['draw', '무', pD, 'var(--prob-draw)'],
    ['away', '원정 승', pA, 'var(--prob-away)'],
  ]
  const cp = pois(hg, at[0]) * pois(ag, at[1])

  return (
    <div className={styles.demo}>
      <div className={styles.demoSide}>
        {[
          ['홈', hg, setHg, 'var(--prob-home-text)'],
          ['원정', ag, setAg, 'var(--prob-away-text)'],
        ].map(([label, v, set, color]) => (
          <div key={label} className={styles.goalRow}>
            <span className={styles.goalLabel}>
              {label} 예상 골
              <strong style={{ color }}>{v.toFixed(1)}</strong>
            </span>
            <span className={styles.steppers}>
              <button type="button" className="btn" aria-label={`${label} 예상 골 줄이기`} onClick={() => bump(set, v, -0.2)}>−</button>
              <button type="button" className="btn" aria-label={`${label} 예상 골 늘리기`} onClick={() => bump(set, v, 0.2)}>+</button>
            </span>
          </div>
        ))}
        <span className="small muted">승·무·패 확률 · 눌러서 해당 스코어 보기</span>
        <div className={styles.outcomes} role="group" aria-label="승무패 확률">
          {outcomes.map(([k, label, p, color]) => (
            <button
              key={k}
              type="button"
              aria-pressed={pick === k}
              style={{ flexGrow: Math.round(p * 100), background: color, opacity: !pick || pick === k ? 1 : 0.45 }}
              onClick={() => setPick((x) => (x === k ? null : k))}
            >
              {label} {Math.round(p * 100)}%
            </button>
          ))}
        </div>
      </div>
      <div className={styles.demoGrid}>
        <div className={styles.grid} role="group" aria-label="스코어 확률표">
          <span className={styles.corner}>홈 ↓<br />원정 →</span>
          {[0, 1, 2, 3, 4].map((a) => <span key={`c${a}`} className={styles.colHead}>{a}골</span>)}
          {[0, 1, 2, 3, 4].map((h) => (
            <Row key={h} h={h} hg={hg} ag={ag} max={top[2]} at={at} inPick={inPick} onPick={(c) => setCell(c)} />
          ))}
        </div>
        <p className={styles.readout} aria-live="polite">
          홈 {at[0]} : {at[1]} 원정 — 이 스코어가 나올 확률 {(cp * 100).toFixed(1)}%
          {at[0] === top[0] && at[1] === top[1] ? ' (가장 가능성 높은 스코어)' : ''}
        </p>
      </div>
    </div>
  )
}

function Row({ h, hg, ag, max, at, inPick, onPick }) {
  return (
    <>
      <span className={styles.rowHead}>{h}골</span>
      {[0, 1, 2, 3, 4].map((a) => {
        const p = pois(hg, h) * pois(ag, a)
        const t = p / max
        const on = at[0] === h && at[1] === a
        return (
          <button
            key={a}
            type="button"
            aria-pressed={on}
            aria-label={`홈 ${h}골, 원정 ${a}골: ${(p * 100).toFixed(1)}%`}
            className={styles.cell}
            style={{
              background: `rgb(5 150 105 / ${(0.06 + t * 0.84).toFixed(2)})`,
              color: t > 0.5 ? '#ffffff' : 'var(--text)',
              opacity: inPick(h, a) ? 1 : 0.3,
            }}
            onClick={() => onPick([h, a])}
          >
            {(p * 100).toFixed(1)}
          </button>
        )
      })}
    </>
  )
}
