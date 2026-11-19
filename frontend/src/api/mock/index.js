// mock 모드(`npm run dev:mock`)용 가짜 서버. 응답 모양은 docs/api 예시와 frontend/API_PROPOSAL.md를 따른다
// - 모델로 계산한 값 (11-19 데이터, 서비스 모델 ≤2025 학습, 모두 경기 전 정보만 사용):
//     matches.json(1~10라운드는 경기 전 예측 재현) · prediction-history.json · ratings.json · simulation.json · performance.json
// - 샘플 값 (samples.js): 선수·결장·예측 게임 참여자·운영 기록·뉴스 제목 → 시안처럼 [ ] 자리 표시
// 로그인·픽·알림 설정은 이 브라우저 localStorage에만 저장된다
import matches from './matches.json'
import standings from './standings.json'
import teams from './teams.json'
import freshness from './freshness.json'
import teamDetail from './team-detail.json'
import accuracy from './accuracy.json'
import detailFinished from './match-detail-finished.json'
import detailScheduled from './match-detail-scheduled.json'
import history from './prediction-history.json'
import ratings from './ratings.json'
import simulation from './simulation.json'
import performance from './performance.json'
import {
  ABSENCES, ADMIN_CHECKS, ADMIN_RUNS, PARTICIPANTS, leaderboardSample, newsSample, playerGames, seeded, squadFor,
} from './samples.js'
import { groupByMatchday, currentRound, isFinished, isOpen } from '../../lib/rounds.js'
import { pickFeatured } from '../../lib/featured.js'
import { pickPoints, probOf, topOutcome } from '../../lib/prob.js'

const ok = (body) => ({ status: 200, body })
const fail = (status, title, detail) => ({ status, body: { title, status, detail } })
const notFound = (path) => fail(404, 'Not Found', `${path} not found`)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const TEAM_BY_ID = Object.fromEntries(teams.items.map((t) => [t.id, t]))
const TEAM_BY_TLA = Object.fromEntries(teams.items.map((t) => [t.tla, t]))
const RATING_BY_ID = Object.fromEntries(ratings.items.map((r) => [r.team.id, r]))
const ROUNDS = groupByMatchday(matches.items)

// ── 이 브라우저에만 남는 상태 ──
const store = {
  get(key, fallback) {
    try {
      const v = localStorage.getItem(`eplplus:mock:${key}`)
      return v ? JSON.parse(v) : fallback
    } catch {
      return fallback
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(`eplplus:mock:${key}`, JSON.stringify(value))
    } catch {
      /* 저장 못 하면 이번 화면에서만 유지 */
    }
  },
}

// 팬 투표 샘플: 확률이 높은 쪽으로 조금 더 몰리게 (경기마다 같은 값)
const votes = new Map()
function voteCounts(m) {
  if (!votes.has(m.id)) {
    const p = m.prediction
    const rnd = seeded(m.id)
    const total = 600 + Math.round(rnd() * 500)
    if (!p) votes.set(m.id, { home: 0, draw: 0, away: 0 })
    else {
      const w = [p.pHome ** 1.3, p.pDraw ** 1.8, p.pAway ** 1.3]
      const s = w[0] + w[1] + w[2]
      const home = Math.round((total * w[0]) / s)
      const draw = Math.round((total * w[1]) / s)
      votes.set(m.id, { home, draw, away: total - home - draw })
    }
  }
  return votes.get(m.id)
}

function squadOf(team) {
  const played = matches.items.filter((m) => isFinished(m) && (m.home.id === team.id || m.away.id === team.id)).length
  return squadFor(team, RATING_BY_ID[team.id], played)
}

function absencesFor(team) {
  return squadOf(team).filter((p) => p.status !== 'available')
}

function matchDetail(m) {
  const base = isFinished(m) ? detailFinished : detailScheduled
  const row = (teamId) => standings.items.find((r) => r.team.id === teamId) ?? null
  const v = voteCounts(m)
  const total = v.home + v.draw + v.away
  let result = null
  if (isFinished(m) && m.prediction) {
    const actual = m.homeScore > m.awayScore ? 'HOME' : m.homeScore === m.awayScore ? 'DRAW' : 'AWAY'
    const aiPick = topOutcome(m.prediction)
    const fanPick = total ? ['HOME', 'DRAW', 'AWAY'][[v.home, v.draw, v.away].indexOf(Math.max(v.home, v.draw, v.away))] : null
    result = { actual, aiPick, aiHit: aiPick === actual, fanPick, fanHit: fanPick === actual }
  }
  return {
    ...base,
    match: { ...m, updatedAt: '2026-11-19T04:17:22Z' },
    scorers: { home: [], away: [] },
    comparison: { home: row(m.home.id), away: row(m.away.id) },
    headToHead: { matches: [], homeWins: 0, draws: 0, awayWins: 0 },
    unavailable: { home: isFinished(m) ? [] : absencesFor(m.home), away: isFinished(m) ? [] : absencesFor(m.away) },
    stats: null,
    modelScore: accuracy,
    vote: { ...v, total, open: isOpen(m) },
    result,
    predictionHistory: history[m.id] ?? [],
  }
}

// ── 예측 게임 ──
function gameRound() {
  const round = currentRound(ROUNDS)
  return { matchday: round.matchday, matches: pickFeatured(round) }
}

function modelGamePoints() {
  return matches.items
    .filter((m) => isFinished(m) && m.prediction)
    .reduce((sum, m) => {
      const pick = topOutcome(m.prediction)
      const actual = m.homeScore > m.awayScore ? 'HOME' : m.homeScore === m.awayScore ? 'DRAW' : 'AWAY'
      return pick === actual ? sum + pickPoints(probOf(m.prediction, pick)) : sum
    }, 0)
}

function leaderboard(user) {
  const modelPoints = modelGamePoints()
  const others = leaderboardSample(modelPoints)
  const above = Math.round(PARTICIPANTS * 0.153)
  const rows = others.slice(0, 10).map((r, i) => ({ rank: i + 1, ...r }))
  return {
    participants: PARTICIPANTS,
    top: rows,
    model: { rank: above + 1, name: '모델 (기준선)', points: modelPoints },
    me: user ? { rank: PARTICIPANTS, name: user.nickname, points: 0 } : null,
    aboveModel: above,
  }
}

const seasonOptions = () => {
  const sorted = [...simulation.items].sort((a, b) => b.title - a.title)
  const top = sorted.slice(0, 4).map((r) => ({ teamId: r.team.id, team: r.team, p: r.title }))
  const rest = 1 - top.reduce((s, r) => s + r.p, 0)
  return [...top, { teamId: 0, team: null, label: '그 외 팀', p: Math.max(rest, 0.001) }]
    .map((o) => ({ ...o, points: Math.round((1 - o.p) * 500) }))
}

// 관리자 화면 예측 대상: 결장 샘플이 걸린 예정 경기
function adminAbsences() {
  const custom = store.get('absences', [])
  const rows = ABSENCES.map((a) => {
    const team = TEAM_BY_TLA[a.tla]
    const m = matches.items.find((x) => !isFinished(x) && (x.home.id === team.id || x.away.id === team.id))
    return { match: m && { id: m.id, home: m.home, away: m.away }, team, player: `[선수 ${a.n}]`, attShare: a.attShare,
      dfnShare: a.dfnShare, status: a.status, applied: a.status === 'out', source: a.source }
  })
  return [...rows, ...custom]
}

export async function mockFetch(path, { method = 'GET', body } = {}) {
  await sleep(120)
  const url = new URL(path, 'http://mock')
  const p = url.pathname
  const q = url.searchParams
  let m
  const user = store.get('user', null)

  // ── 경기 ──
  if (method === 'GET' && p === '/api/matches') {
    let items = matches.items
    if (q.get('matchday')) items = items.filter((x) => x.matchday === Number(q.get('matchday')))
    if (q.get('team')) items = items.filter((x) => x.home.id === Number(q.get('team')) || x.away.id === Number(q.get('team')))
    return ok({ items })
  }
  if ((m = p.match(/^\/api\/matches\/(\d+)$/)) && method === 'GET') {
    const found = matches.items.find((x) => x.id === Number(m[1]))
    return found ? ok(matchDetail(found)) : notFound(p)
  }
  if ((m = p.match(/^\/api\/matches\/(\d+)\/vote$/)) && method === 'POST') {
    const found = matches.items.find((x) => x.id === Number(m[1]))
    if (!found) return notFound(p)
    const key = { HOME: 'home', DRAW: 'draw', AWAY: 'away' }[body?.choice]
    if (!key) return fail(400, 'Bad Request', 'choice must be HOME, DRAW or AWAY')
    if (!isOpen(found)) return fail(409, 'Conflict', `Voting is closed: match status is ${found.status}`)
    const v = voteCounts(found)
    v[key] += 1
    return ok({ ...v, total: v.home + v.draw + v.away })
  }

  // ── 리그 · 팀 ──
  if (p === '/api/standings') return ok(standings)
  if (p === '/api/teams') return ok(teams)
  if ((m = p.match(/^\/api\/teams\/(\d+)$/))) {
    const team = TEAM_BY_ID[Number(m[1])]
    if (!team) return notFound(p)
    const upcoming = matches.items.filter((x) => !isFinished(x) && (x.home.id === team.id || x.away.id === team.id)).slice(0, 5)
    const squad = squadOf(team)
    return ok({ ...teamDetail, team, upcomingMatches: upcoming, unavailable: squad.filter((s) => s.status !== 'available'),
      keyPlayers: squad.filter((s) => s.position !== 'GK').sort((a, b) => b.attShare - a.attShare).slice(0, 5),
      rating: RATING_BY_ID[team.id] ?? null })
  }
  if ((m = p.match(/^\/api\/players\/(\d+)$/))) {
    const id = Number(m[1])
    const team = TEAM_BY_ID[Math.floor(id / 100)]
    const player = team && squadOf(team).find((s) => s.id === id)
    if (!player) return notFound(p)
    const squad = squadOf(team).sort((a, b) => b.attShare - a.attShare)
    const teamMatches = matches.items
      .filter((x) => isFinished(x) && (x.home.id === team.id || x.away.id === team.id))
      .map((x) => ({ id: x.id, kickoffAt: x.kickoffAt, opponent: x.home.id === team.id ? x.away : x.home, venue: x.home.id === team.id ? 'HOME' : 'AWAY' }))
    const next = matches.items.find((x) => !isFinished(x) && (x.home.id === team.id || x.away.id === team.id)) ?? null
    return ok({ player: { ...player, team, shareRank: squad.findIndex((s) => s.id === id) + 1 }, games: playerGames(player, teamMatches),
      nextMatch: next, rating: RATING_BY_ID[team.id] ?? null })
  }
  if (p === '/api/ratings') return ok(ratings)
  if (p === '/api/simulation') return ok(simulation)
  if (p === '/api/news') {
    let items = newsSample(TEAM_BY_TLA)
    if (q.get('team')) items = items.filter((n) => n.teams.some((t) => t.id === Number(q.get('team'))))
    if (q.get('sort') === 'relevance') items = [...items].sort((a, b) => b.teams.length - a.teams.length)
    const page = Number(q.get('page') ?? 0)
    const size = Number(q.get('size') ?? 8)
    return ok({ items: items.slice(page * size, page * size + size), page, size, hasNext: (page + 1) * size < items.length })
  }

  // ── 모델 ──
  if (p === '/api/predictions/accuracy') return ok(accuracy)
  if (p === '/api/predictions/performance') return ok(performance)
  if (p === '/api/meta/freshness') return ok(freshness)

  // ── 로그인 (mock: 닉네임만) ──
  if (p === '/api/auth/me') return user ? ok(user) : fail(401, 'Unauthorized', 'login required')
  if (p === '/api/auth/login' && method === 'POST') {
    const nickname = String(body?.nickname ?? '').trim()
    if (nickname.length < 2 || nickname.length > 12) return fail(400, 'Bad Request', 'nickname must be 2-12 chars')
    const u = { nickname, email: body?.email ?? null, admin: nickname === 'admin' }
    store.set('user', u)
    return ok(u)
  }
  if (p === '/api/auth/logout' && method === 'POST') {
    store.set('user', null)
    return ok({})
  }

  // ── 예측 게임 ──
  if (p === '/api/game' && method === 'GET') {
    const lb = leaderboard(user)
    return ok({ participants: PARTICIPANTS, round: gameRound(), myPicks: user ? store.get('picks', {}) : {},
      seasonPick: user ? store.get('seasonPick', null) : null, seasonOptions: seasonOptions(), seasonDeadline: '2027-01-31T23:59:00Z',
      leaderboard: lb, stats: { lastRoundAverage: 5.1, lastRoundMatches: 10 } })
  }
  if (p === '/api/game/picks' && method === 'PUT') {
    if (!user) return fail(401, 'Unauthorized', 'login required')
    const open = new Set(gameRound().matches.filter(isOpen).map((x) => String(x.id)))
    const picks = Object.fromEntries(Object.entries(body?.picks ?? {}).filter(([id, c]) => open.has(id) && ['HOME', 'DRAW', 'AWAY'].includes(c)))
    store.set('picks', { ...store.get('picks', {}), ...picks })
    return ok({ picks: store.get('picks', {}) })
  }
  if (p === '/api/game/season-pick' && method === 'PUT') {
    if (!user) return fail(401, 'Unauthorized', 'login required')
    store.set('seasonPick', body?.teamId ?? null)
    return ok({ seasonPick: body?.teamId ?? null })
  }
  if (p === '/api/game/leaderboard') return ok(leaderboard(user))
  if (p === '/api/game/me') {
    if (!user) return fail(401, 'Unauthorized', 'login required')
    const picks = store.get('picks', {})
    const rows = Object.entries(picks).map(([id, choice]) => {
      const x = matches.items.find((mm) => mm.id === Number(id))
      return x && { match: x, choice, modelP: probOf(x.prediction, choice), points: pickPoints(probOf(x.prediction, choice)), status: isFinished(x) ? 'settled' : 'pending' }
    }).filter(Boolean)
    return ok({ user, points: 0, rank: PARTICIPANTS, participants: PARTICIPANTS, picks: rows, seasonPick: store.get('seasonPick', null) })
  }

  // ── 알림 설정 ──
  if (p === '/api/me/alerts') {
    if (!user) return fail(401, 'Unauthorized', 'login required')
    if (method === 'PUT') {
      store.set('alerts', body)
      return ok(body)
    }
    return ok(store.get('alerts', { teamIds: [57], lineup: true, bigChange: true, result: false, gameDeadline: true }))
  }

  // ── 관리자 ──
  if (p === '/api/admin/overview') {
    return ok({ lastBatch: ADMIN_RUNS[0], modelVersion: 'xg-poisson-v1', trainedThrough: '2025/26', apiCalls: { used: 82, limit: 100 },
      nextJob: { at: '2026-11-21T11:30:00Z', job: '맨시티 vs 풀럼 라인업 반영' }, runs: ADMIN_RUNS, checks: ADMIN_CHECKS,
      absences: adminAbsences(), freshness: freshness.items })
  }
  if (p === '/api/admin/absences' && method === 'POST') {
    const m2 = matches.items.find((x) => x.id === Number(body?.matchId))
    const team = TEAM_BY_ID[Number(body?.teamId)]
    if (!m2 || !team || !body?.player) return fail(400, 'Bad Request', 'matchId, teamId, player required')
    const row = { match: { id: m2.id, home: m2.home, away: m2.away }, team, player: body.player, attShare: Number(body.attShare) || 0,
      dfnShare: Number(body.dfnShare) || 0, status: body.status === 'doubt' ? 'doubt' : 'out', applied: body.status !== 'doubt', source: body.source || '' }
    store.set('absences', [...store.get('absences', []), row])
    return ok(row)
  }
  return notFound(p)
}
