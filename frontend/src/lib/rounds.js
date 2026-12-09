// 경기 목록 → 라운드 묶음, 지금 라운드 찾기
import { formatDotDate, formatKstDate, formatKstDay, formatShortDate, kstDateKey } from './time.js'

/** 프리미어리그 한 시즌 라운드 수 (20팀 × 2) */
export const SEASON_ROUNDS = 38

// 끝난 경기: FINISHED와 AWARDED(몰수·판정승, 점수 있음). 서버 게임 정산과 같은 규칙 (C2, 11-29)
export const isFinished = (m) => m.status === 'FINISHED' || m.status === 'AWARDED'
// 연기·취소: 이번 라운드를 정할 때 빼고, 다음 경기로도 보지 않는다
export const isVoid = (m) => m.status === 'POSTPONED' || m.status === 'CANCELLED'
export const isOpen = (m) => m.status === 'SCHEDULED' || m.status === 'TIMED'

const byKickoff = (a, b) => a.kickoffAt.localeCompare(b.kickoffAt) || a.id - b.id

/** 첫 날짜와 끝 날짜가 같으면 하나만, 다르면 'A – B' */
const span = (fmt, first, last) => (fmt(first) === fmt(last) ? fmt(first) : `${fmt(first)} – ${fmt(last)}`)

/** [{matchday, matches(킥오프 순), range: '11월 21일 (토) – 11월 24일 (화)', short: '11/21(토) – 11/23(월)', dots: '11.21 – 11.24'}] */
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
      return {
        matchday,
        matches: sorted,
        range: span(formatKstDate, first, last),
        short: span(formatShortDate, first, last),
        dots: span(formatDotDate, first, last),
      }
    })
}

/** 고를 수 있는 라운드 수: 보통 38, 데이터에 더 큰 라운드 번호가 있으면 그것까지 */
export function roundCount(rounds) {
  return Math.max(SEASON_ROUNDS, rounds.at(-1)?.matchday ?? 0)
}

/**
 * 주소의 ?round 값 → 보여 줄 라운드 번호. 1..roundCount 안의 정수가 아니면(없음·'99'·'0'·'abc'·'1.5') 지금 라운드
 * 데이터가 없는 라운드 번호도 범위 안이면 그대로 돌려준다 (화면이 '아직 없음'을 보여 준다)
 */
export function pickRound(param, rounds, current) {
  if (typeof param === 'string' && /^\d+$/.test(param)) {
    const n = Number(param)
    if (n >= 1 && n <= roundCount(rounds)) return n
  }
  return current?.matchday ?? 1
}

/** 한 라운드 경기(킥오프 순) → 한국 시간 날짜별 묶음 [{key: '2026-12-13', date: '12월 13일', weekday: '일요일', matches}] */
export function groupByKstDate(matches) {
  const days = new Map()
  for (const m of matches) {
    const key = kstDateKey(m.kickoffAt)
    if (!days.has(key)) days.set(key, { key, ...formatKstDay(m.kickoffAt), matches: [] })
    days.get(key).matches.push(m)
  }
  return [...days.values()]
}

/**
 * 아직 안 끝난(연기·취소 제외) 경기가 있는 첫 라운드 (모두 끝났으면 마지막 라운드)
 * 서버 게임의 '이번 라운드'와 같은 규칙: 연기 경기는 원래 라운드 번호를 가져서, 빼지 않으면 그 라운드가 몇 주째 '이번 라운드'로 남는다
 */
export function currentRound(rounds) {
  return rounds.find((r) => r.matches.some((m) => !isFinished(m) && !isVoid(m))) ?? rounds.at(-1) ?? null
}

/** 모든 경기가 끝난(연기·취소는 빼고 본다) 마지막 라운드 */
export function lastFinishedRound(rounds) {
  return [...rounds].reverse().find((r) => r.matches.some(isFinished) && r.matches.every((m) => isFinished(m) || isVoid(m))) ?? null
}

/** 결과 보기 주소 = 그 라운드의 홈 일정 · 결과 (예전 /results, 모델 성적의 '라운드별 결과 보기'). 라운드가 없으면 일정 위치만 */
export const resultsPath = (round) => (round ? `/?round=${round.matchday}#schedule` : '/#schedule')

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
  return items.filter((m) => !isFinished(m) && !isVoid(m) && (m.home.id === teamId || m.away.id === teamId)).sort(byKickoff)[0] ?? null
}
