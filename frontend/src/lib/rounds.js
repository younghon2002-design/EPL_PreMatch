// 경기 목록 → 라운드 묶음, 지금 라운드 찾기
import { formatKstDate, formatShortDate } from './time.js'

export const isFinished = (m) => m.status === 'FINISHED'
export const isOpen = (m) => m.status === 'SCHEDULED' || m.status === 'TIMED'

const byKickoff = (a, b) => a.kickoffAt.localeCompare(b.kickoffAt) || a.id - b.id

/** [{matchday, matches(킥오프 순), range: '11월 21일 (토) – 11월 24일 (화)', short: '11/21(토) – 11/23(월)'}] */
export function groupByMatchday(items) {
  const map = new Map()
  for (const m of items) {
    if (!map.has(m.matchday)) map.set(m.matchday, [])
    map.get(m.matchday).push(m)
  }
  return [...map.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([matchday, matches]) => {
      const sorted = [...matches].sort(byKickoff)
      const first = sorted[0].kickoffAt
      const last = sorted.at(-1).kickoffAt
      const range = formatKstDate(first) === formatKstDate(last) ? formatKstDate(first) : `${formatKstDate(first)} – ${formatKstDate(last)}`
      const short = formatShortDate(first) === formatShortDate(last) ? formatShortDate(first) : `${formatShortDate(first)} – ${formatShortDate(last)}`
      return { matchday, matches: sorted, range, short }
    })
}

/** 아직 안 끝난 경기가 있는 첫 라운드 (모두 끝났으면 마지막 라운드) */
export function currentRound(rounds) {
  return rounds.find((r) => r.matches.some((m) => !isFinished(m))) ?? rounds.at(-1) ?? null
}

/** 모든 경기가 끝난 마지막 라운드 */
export function lastFinishedRound(rounds) {
  return [...rounds].reverse().find((r) => r.matches.every(isFinished)) ?? null
}

/** 가장 최근 예측 계산 시각 */
export function latestPredictedAt(items) {
  return items.map((m) => m.prediction?.predictedAt).filter(Boolean).sort().at(-1) ?? null
}

/** 경기 결과 코드 HOME · DRAW · AWAY */
export function outcome(m) {
  if (m.homeScore === null || m.homeScore === undefined) return null
  return m.homeScore > m.awayScore ? 'HOME' : m.homeScore === m.awayScore ? 'DRAW' : 'AWAY'
}

/** 팀 기준 최근 n경기 결과 ['W','D','L'] (오래된 것 → 최근) */
export function teamForm(items, teamId, n = 5) {
  return items
    .filter((m) => isFinished(m) && (m.home.id === teamId || m.away.id === teamId))
    .sort(byKickoff)
    .slice(-n)
    .map((m) => {
      const o = outcome(m)
      if (o === 'DRAW') return 'D'
      return (o === 'HOME') === (m.home.id === teamId) ? 'W' : 'L'
    })
}

/** 팀의 다음 경기 */
export function nextMatch(items, teamId) {
  return items.filter((m) => !isFinished(m) && (m.home.id === teamId || m.away.id === teamId)).sort(byKickoff)[0] ?? null
}
