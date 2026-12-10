// 팀 시즌 기록 (GET /api/teams/{id}/season-stats) 화면용 계산 (12-10 시안 Team·TeamStats)
import { expectedGoals, summarize } from './poisson.js'

export const ABSENCE_ALPHA = 0.5 // 결장 선수 몫 중 대체 선수가 메우지 못하는 비율 (모델 가정값, 검증 전. PlayerPage와 같은 값)

const n1 = (v) => (v == null ? '—' : (Math.round(v * 10) / 10).toFixed(1))

/** 순위 글자색: 1~5위 좋음, 16위 아래 나쁨, 그 사이 보통 */
export const rankTone = (rank) => (rank == null ? 'mid' : rank <= 5 ? 'good' : rank <= 15 ? 'mid' : 'bad')

/** 리그 평균보다 좋은지 (lowerIsBetter면 낮을수록 좋다). 값이 없으면 null */
export function betterThanAvg(m) {
  if (!m || m.perMatch == null || m.leagueAvg == null) return null
  return m.lowerIsBetter ? m.perMatch <= m.leagueAvg : m.perMatch >= m.leagueAvg
}

// 기대 대비 차이: 통계(xG)가 있는 경기만 xG에 들어가므로, 경기 수가 다르면 경기당 차이 × xG 경기 수로 맞춘다
function gap(actual, expected) {
  if (!actual || !expected || actual.value == null || expected.value == null || !expected.matches) return null
  const d = actual.matches === expected.matches ? actual.value - expected.value : (actual.perMatch - expected.perMatch) * expected.matches
  return Math.round(d * 10) / 10
}

const NEUTRAL = 1.5 // 이보다 작은 차이는 중립 문장 (12-10 영훈)

/** 공격·수비 한 줄 요약 {tone: good|bad|neutral, text}. 규칙으로 만든 문장이다 */
export function attackSummary(metrics) {
  const d = gap(metrics?.goalsFor, metrics?.xg)
  if (d == null) return null
  const xg = n1(metrics.xg.value)
  if (d <= -NEUTRAL) return { tone: 'bad', text: `기대 득점 ${xg}보다 ${n1(-d)}골 적게 넣었습니다. 만든 기회에 비해 마무리가 아쉽습니다.` }
  if (d >= NEUTRAL) return { tone: 'good', text: `기대 득점 ${xg}보다 ${n1(d)}골 더 넣었습니다. 기회에 비해 마무리가 좋습니다.` }
  return { tone: 'neutral', text: `기대 득점 ${xg}와 비슷하게 넣었습니다. 만든 기회만큼 골을 넣고 있습니다.` }
}

export function defenseSummary(metrics) {
  const d = gap(metrics?.goalsAgainst, metrics?.xga)
  if (d == null) return null
  const xga = n1(metrics.xga.value)
  if (d <= -NEUTRAL) return { tone: 'good', text: `기대 실점 ${xga}보다 ${n1(-d)}골 덜 내줬습니다. 내준 기회에 비해 실점을 잘 막고 있습니다.` }
  if (d >= NEUTRAL) return { tone: 'bad', text: `기대 실점 ${xga}보다 ${n1(d)}골 더 내줬습니다. 내준 기회에 비해 실점이 많습니다.` }
  return { tone: 'neutral', text: `기대 실점 ${xga}와 비슷하게 내줬습니다. 내준 기회만큼 실점하고 있습니다.` }
}

/** 득점 − 기대 득점 (팀 상세 득점 칸) */
export const goalsGap = (metrics) => gap(metrics?.goalsFor, metrics?.xg)

/**
 * 막대 행 하나 {label, value, note, rank, tone, better, w, avg, aria}
 * show: 'per'(경기당, dec 자리)·'total'(합계 + unit)·'pct'(%). 막대는 항상 경기당 값(비율은 %)을 max에 비춘다
 */
export function metricRow(metrics, key, label, { show = 'per', dec = 2, unit = '', max, note = null } = {}) {
  const m = metrics?.[key]
  if (!m || m.perMatch == null) return null
  const value = show === 'pct' ? `${n1(m.value)}%` : show === 'total' ? `${m.value}${unit}` : Number(m.perMatch).toFixed(dec)
  const avgShown = m.leagueAvg == null ? '—' : show === 'pct' ? `${n1(m.leagueAvg)}%` : Number(m.leagueAvg).toFixed(2)
  return {
    key, label, value, note, rank: m.rank, tone: rankTone(m.rank), better: betterThanAvg(m),
    w: Math.min(100, (m.perMatch / max) * 100),
    avg: m.leagueAvg == null ? null : Math.min(100, (m.leagueAvg / max) * 100),
    aria: `${label} ${value}, 리그 평균 ${avgShown}${show === 'total' ? '(경기당)' : ''}, 20팀 중 ${m.rank ?? '—'}위`,
  }
}

/**
 * 키플레이어: 다음 경기 피처(att·dfn·elo)에서 그 선수 몫을 빼고(모델 가정) 이 팀 승 확률을 다시 계산한다 (12-10 영훈)
 * att × (1 − α × attShare), dfn × (1 + α × dfnShare). 운영 예측엔 결장 보정이 없으므로 '모델 가정 기준'으로만 보인다
 * Elo 기준선 예측이면 features에 att가 없어 null (칸을 숨긴다)
 */
export function keyPlayerImpacts(next, teamId, model, candidates, limit = 4) {
  const f = next?.prediction?.features
  if (!f || !model || f.attHome == null || f.attAway == null || f.dfnHome == null || f.dfnAway == null) return null
  const home = next.home.id === teamId
  const H = { att: f.attHome, dfn: f.dfnHome, elo: f.eloHome ?? 1500 }
  const A = { att: f.attAway, dfn: f.dfnAway, elo: f.eloAway ?? 1500 }
  const winOf = (h, a) => {
    const [lh, la] = expectedGoals(model, h, a)
    const s = summarize(lh, la)
    return home ? s.pHome : s.pAway
  }
  const base = winOf(H, A)
  const seen = new Set()
  const rows = []
  for (const p of candidates) {
    if (!p || p.id == null || seen.has(p.id)) continue
    seen.add(p.id)
    const as = p.attShare ?? 0
    const ds = p.dfnShare ?? 0
    if (as <= 0 && ds <= 0) continue
    const mine = home ? H : A
    const after = { ...mine, att: mine.att * (1 - ABSENCE_ALPHA * as), dfn: mine.dfn * (1 + ABSENCE_ALPHA * ds) }
    const win = home ? winOf(after, A) : winOf(H, after)
    rows.push({ player: p, delta: Math.round((win - base) * 100) })
  }
  rows.sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta) || (b.player.attShare ?? 0) - (a.player.attShare ?? 0))
  return { base: Math.round(base * 100), opponent: home ? next.away : next.home, home, rows: rows.slice(0, limit) }
}
