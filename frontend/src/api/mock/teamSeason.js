// 팀 시즌 기록 mock (GET /api/teams/{id}/season-stats, conventions '팀 시즌 기록' 12-10)
// 가짜 경기 결과로 점수 항목을 세고, 통계 항목은 경기 예측 피처(xG)에서 seeded로 만든다. 순위·리그 평균은 20팀 사이에서 매긴다
import { seeded } from './samples.js'
import { teamPlayers } from './players.js'

const r2 = (x) => Math.round(x * 100) / 100
const r1 = (x) => Math.round(x * 10) / 10

// 경기 하나의 팀별 통계 (양쪽 같은 seed라 상대 값과 맞물린다)
function statsOf(m) {
  const rnd = seeded(m.id * 7 + 13)
  const f = m.prediction?.features ?? {}
  const xh = f.xgHome ?? 1.3 + rnd()
  const xa = f.xgAway ?? 1.1 + rnd()
  const side = (xg, oppXg) => {
    const shots = Math.max(3, Math.round(xg * 6.5 + rnd() * 5))
    return {
      xg: r2(Math.max(0.1, xg + (rnd() - 0.5) * 0.6)),
      shots,
      shotsOnTarget: Math.round(shots * (0.28 + rnd() * 0.15)),
      passes: Math.round(380 + (xg / (xg + oppXg)) * 300 + rnd() * 60),
      corners: Math.round(2 + xg * 2 + rnd() * 3),
      fouls: Math.round(7 + rnd() * 7),
      yellow: Math.floor(rnd() * 3.4),
      red: rnd() < 0.05 ? 1 : 0,
    }
  }
  const home = side(xh, xa)
  const away = side(xa, xh)
  const possH = Math.round(Math.min(72, Math.max(28, 50 + (xh - xa) * 9 + (rnd() - 0.5) * 8)))
  home.possession = possH
  away.possession = 100 - possH
  for (const s of [home, away]) {
    const rate = 0.76 + (s.possession / 100) * 0.2 + rnd() * 0.03
    s.accurate = Math.round(s.passes * rate)
  }
  return { home, away }
}

const METRICS = [
  ['goalsFor', false], ['goalsAgainst', true], ['xg', false], ['xga', true], ['shots', false], ['shotsOnTarget', false],
  ['shotsAgainst', true], ['possession', false], ['passAccuracy', false], ['corners', false], ['fouls', true],
  ['yellowCards', true], ['redCards', true], ['cleanSheets', false],
]
const RATIO = new Set(['possession', 'passAccuracy'])

function rawOf(team, finished) {
  const games = finished.filter((m) => m.home.id === team.id || m.away.id === team.id)
  const rec = () => ({ played: 0, won: 0, draw: 0, lost: 0, points: 0, goalsFor: 0, goalsAgainst: 0, xg: 0, xgMatches: 0 })
  const home = rec(), away = rec()
  const sum = Object.fromEntries(METRICS.map(([k]) => [k, 0]))
  let passes = 0, accurate = 0
  const recent = []
  const rnd = seeded(team.id * 31 + 7)
  const ratings = []
  for (const m of games) {
    const isHome = m.home.id === team.id
    const gf = isHome ? m.homeScore : m.awayScore
    const ga = isHome ? m.awayScore : m.homeScore
    const s = statsOf(m)
    const me = isHome ? s.home : s.away
    const op = isHome ? s.away : s.home
    const side = isHome ? home : away
    side.played += 1
    side.goalsFor += gf
    side.goalsAgainst += ga
    side.xg += me.xg
    side.xgMatches += 1
    const res = gf > ga ? 'W' : gf === ga ? 'D' : 'L'
    if (res === 'W') side.won += 1
    else if (res === 'D') side.draw += 1
    else side.lost += 1
    sum.goalsFor += gf
    sum.goalsAgainst += ga
    sum.xg += me.xg
    sum.xga += op.xg
    sum.shots += me.shots
    sum.shotsOnTarget += me.shotsOnTarget
    sum.shotsAgainst += op.shots
    sum.possession += me.possession
    sum.corners += me.corners
    sum.fouls += me.fouls
    sum.yellowCards += me.yellow
    sum.redCards += me.red
    sum.cleanSheets += ga === 0 ? 1 : 0
    passes += me.passes
    accurate += me.accurate
    ratings.push(6.4 + (gf - ga) * 0.18 + rnd() * 0.5)
    recent.push({ matchId: m.id, opponent: isHome ? m.away : m.home, venue: isHome ? 'HOME' : 'AWAY', goalsFor: gf, goalsAgainst: ga, result: res, kickoffAt: m.kickoffAt })
  }
  for (const side of [home, away]) {
    side.points = side.won * 3 + side.draw
    side.xg = side.xgMatches ? r2(side.xg) : null
  }
  const n = games.length
  const metrics = {}
  for (const [k, lower] of METRICS) {
    let value = sum[k]
    if (k === 'possession') value = n ? r1(sum.possession / n) : null
    else if (k === 'passAccuracy') value = passes ? r1((100 * accurate) / passes) : null
    else if (k === 'xg' || k === 'xga') value = r2(value)
    const perMatch = !n ? null : RATIO.has(k) ? value : r2(value / n)
    metrics[k] = { value: n ? value : null, perMatch, leagueAvg: null, rank: null, lowerIsBetter: lower, matches: n }
  }
  const record = { played: n, won: home.won + away.won, draw: home.draw + away.draw, lost: home.lost + away.lost, points: home.points + away.points }
  recent.sort((a, b) => (b.kickoffAt < a.kickoffAt ? -1 : 1))
  const ratingValue = ratings.length ? r2(ratings.reduce((a, b) => a + b, 0) / ratings.length) : null
  return { record, home, away, metrics, recent: recent.slice(0, 5), rating: { value: ratingValue, ratedMatches: ratings.length } }
}

// 공동 순위(1, 1, 3)와 리그 평균 (경기가 있는 팀만)
function rankAll(rows, get, lower) {
  const vals = rows.map((r) => ({ r, v: get(r) })).filter((x) => x.v != null)
  const avg = vals.length ? Math.round((vals.reduce((a, x) => a + x.v, 0) / vals.length) * 100) / 100 : null
  const sorted = [...vals].sort((a, b) => (lower ? a.v - b.v : b.v - a.v))
  const rank = new Map()
  sorted.forEach((x, i) => rank.set(x.r, i > 0 && sorted[i - 1].v === x.v ? rank.get(sorted[i - 1].r) : i + 1))
  return { avg, rank }
}

let CACHE = null

export function teamSeasonStats(team, teams, matches) {
  if (!CACHE) {
    const finished = matches.filter((m) => (m.status === 'FINISHED' || m.status === 'AWARDED') && m.homeScore != null && m.awayScore != null)
    const rows = teams.map((t) => ({ team: t, ...rawOf(t, finished) }))
    for (const [k, lower] of METRICS) {
      const { avg, rank } = rankAll(rows, (r) => r.metrics[k].perMatch, lower)
      for (const r of rows) {
        r.metrics[k].leagueAvg = RATIO.has(k) && avg != null ? r1(avg) : avg
        r.metrics[k].rank = rank.get(r) ?? null
      }
    }
    const rr = rankAll(rows, (r) => r.rating.value, false)
    for (const r of rows) Object.assign(r.rating, { leagueAvg: rr.avg, rank: rr.rank.get(r) ?? null })
    const asOf = finished.reduce((a, m) => (a && a > m.kickoffAt ? a : m.kickoffAt), null)
    CACHE = { rows, asOf, matches }
  }
  const row = CACHE.rows.find((r) => r.team.id === team.id)
  // 평점 상위 3명: 지금 스쿼드 중 출전 많은 선수에 가짜 평점
  const squad = Object.values(teamPlayers(team, CACHE.matches).squad).flat()
  const rnd = seeded(team.id * 97 + 5)
  const top = squad
    .filter((p) => p.id != null)
    .slice(0, 8)
    .map((p) => ({ player: { id: p.id, webName: p.webName, nameKo: p.nameKo ?? null, position: p.position, team, photoUrl: p.photoUrl ?? null }, rating: r2(6.6 + rnd() * 0.9), ratedMatches: 5 + Math.floor(rnd() * 9) }))
    .sort((a, b) => b.rating - a.rating || b.ratedMatches - a.ratedMatches)
    .slice(0, 3)
  return { team, asOf: CACHE.asOf, record: row.record, metrics: row.metrics, home: row.home, away: row.away, recent: row.recent, rating: { ...row.rating, top } }
}
