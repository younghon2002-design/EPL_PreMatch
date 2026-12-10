// mock 모드(`npm run dev:mock`)용 가짜 서버. 응답 모양은 docs/api 예시(2-2a·2-2b·5·9-a)와 conventions.md를 따른다
// 실제 서버처럼 섞어 둔다 (PR #1 리뷰 M3): 1~2라운드 종료 경기는 예측 없음(null), 12라운드부터는 Elo 기준선 예측
// (features = eloHome·eloAway·eloDiff, 소수 Elo, 일부는 features null), 나머지는 xg-poisson-v1 예측(features에 예상 득점까지)
// - 모델로 계산한 값 (11-19 데이터, 서비스 모델 ≤2025 학습, 모두 경기 전 정보만 사용):
//     matches.json(1~10라운드는 경기 전 예측 재현) · prediction-history.json · ratings.json · simulation.json · performance.json
// - 샘플 값 (samples.js): 선수·결장·예측 게임 참여자·운영 기록·뉴스 제목 → 시안처럼 [ ] 자리 표시
// 프로필·포인트·예측 게임·상점·알림 설정은 mock이 아니라 src/api/local이 처리한다 (실제 모드와 같은 코드, C1)
import rawMatches from './matches.json'
import standings from './standings.json'
import teams from './teams.json'
import freshness from './freshness.json'
import accuracy from './accuracy.json'
import detailFinished from './match-detail-finished.json'
import detailScheduled from './match-detail-scheduled.json'
import history from './prediction-history.json'
import ratings from './ratings.json'
import simulation from './simulation.json'
import performance from './performance.json'
import { ABSENCES, ADMIN_CHECKS, ADMIN_RUNS, newsSample, seeded } from './samples.js'
import { bestXiIndex, bestXiRound, bestXiSelections, lineupsFor, matchPlayer, playerPage, playerRanking, scorersFor, teamPlayers } from './players.js'
import { searchPlayers } from './playerSearch.js'
import { teamSeasonStats } from './teamSeason.js'
import { isFinished, isOpen } from '../../lib/rounds.js'
import { topOutcome } from '../../lib/prob.js'
import { store } from '../local/store.js'

const ok = (body) => ({ status: 200, body })
const fail = (status, title, detail) => ({ status, body: { title, status, detail } })
const notFound = (path) => fail(404, 'Not Found', `${path} not found`)

/** mock 기사 클릭 수 (이 화면을 새로 고치면 처음부터) */
const NEWS_CLICKS = {}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

// 표시 예측 모양을 실제 서버처럼: 예측 없음 · Elo 기준선(xG 키 없음) · features null · xg-poisson 섞기
function serverShape(m) {
  if (m.status === 'FINISHED' && m.matchday <= 2) return { ...m, prediction: null }
  if (m.matchday >= 12 && m.prediction) {
    const f = m.prediction.features ?? {}
    const eloHome = (f.eloHome ?? 1500) + 0.66324816549
    const eloAway = (f.eloAway ?? 1500) + 0.1182736
    const features = m.id % 7 === 0 ? null : { eloAway, eloDiff: Math.round((eloHome - eloAway) / 100 * 1e4) / 1e4, eloHome }
    return { ...m, prediction: { ...m.prediction, modelVersion: 'elo-baseline-v1', features } }
  }
  return m
}
const matches = { items: rawMatches.items.map(serverShape) }

const TEAM_BY_ID = Object.fromEntries(teams.items.map((t) => [t.id, t]))
const TEAM_BY_TLA = Object.fromEntries(teams.items.map((t) => [t.tla, t]))

// 팬 투표 샘플: 확률이 높은 쪽으로 조금 더 몰리게 (경기마다 같은 값)
const votes = new Map()
function voteCounts(m) {
  if (!votes.has(m.id)) {
    const p = m.prediction ?? { pHome: 0.4, pDraw: 0.27, pAway: 0.33 }
    const rnd = seeded(m.id)
    const total = 600 + Math.round(rnd() * 500)
    if (m.id % 11 === 0) votes.set(m.id, { home: 0, draw: 0, away: 0 }) // 투표 0
    else if (m.id % 13 === 0) votes.set(m.id, { home: 300, draw: 120, away: 300 }) // 최다 동률 → fanPick SPLIT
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

const absencesFor = (team) => teamPlayers(team, matches.items).unavailable

// 경기 상세 (2-2b 예시 3·5 + 9-a 예시 2 모양). result는 FINISHED일 때만: 예측이 없으면 aiPick·aiHit null,
// 투표 0이면 fanPick null, 최다 동률이면 'SPLIT'이고 그때 fanHit null (conventions '모델 성적')
function matchDetail(m) {
  const base = isFinished(m) ? detailFinished : detailScheduled
  const row = (teamId) => standings.items.find((r) => r.team.id === teamId) ?? null
  const v = voteCounts(m)
  const total = v.home + v.draw + v.away
  let result = null
  if (isFinished(m)) {
    const actual = m.homeScore > m.awayScore ? 'HOME' : m.homeScore === m.awayScore ? 'DRAW' : 'AWAY'
    const aiPick = m.prediction ? topOutcome(m.prediction) : null
    const top = Math.max(v.home, v.draw, v.away)
    const leaders = ['HOME', 'DRAW', 'AWAY'].filter((_, i) => [v.home, v.draw, v.away][i] === top)
    const fanPick = !total ? null : leaders.length > 1 ? 'SPLIT' : leaders[0]
    result = { actual, aiPick, aiHit: aiPick ? aiPick === actual : null, fanPick,
      fanHit: fanPick && fanPick !== 'SPLIT' ? fanPick === actual : null }
  }
  const h2h = matches.items.filter((x) => isFinished(x) && x.kickoffAt < m.kickoffAt &&
    [x.home.id, x.away.id].sort().join() === [m.home.id, m.away.id].sort().join()).slice(-5).reverse()
  const homeWins = h2h.filter((x) => (x.homeScore > x.awayScore ? x.home.id : x.homeScore < x.awayScore ? x.away.id : null) === m.home.id).length
  const awayWins = h2h.filter((x) => (x.homeScore > x.awayScore ? x.home.id : x.homeScore < x.awayScore ? x.away.id : null) === m.away.id).length
  // 경기 기록: API-Football 원본 19개 항목 모양 그대로 (값이 null인 항목도 있다, 점유율·패스 %는 문자열)
  const stat = (k) => {
    const rnd = seeded(m.id * 3 + k)
    const shots = 6 + Math.round(rnd() * 12)
    const on = Math.round(shots * (0.25 + rnd() * 0.25))
    const blocked = Math.round((shots - on) * rnd() * 0.4)
    const inside = Math.round(shots * (0.55 + rnd() * 0.25))
    const poss = k ? 100 - (40 + (m.id % 21)) : 40 + (m.id % 21)
    const passes = 280 + poss * 4 + Math.round(rnd() * 60)
    const acc = Math.round(passes * (0.74 + rnd() * 0.16))
    const yellow = Math.round(rnd() * 3)
    return [
      { type: 'Shots on Goal', value: on }, { type: 'Shots off Goal', value: shots - on - blocked }, { type: 'Total Shots', value: shots },
      { type: 'Blocked Shots', value: blocked }, { type: 'Shots insidebox', value: inside }, { type: 'Shots outsidebox', value: shots - inside },
      { type: 'Fouls', value: 6 + Math.round(rnd() * 9) }, { type: 'Corner Kicks', value: Math.round(rnd() * 9) },
      { type: 'Offsides', value: Math.round(rnd() * 4) || null }, { type: 'Ball Possession', value: `${poss}%` },
      { type: 'Yellow Cards', value: yellow || null }, { type: 'Red Cards', value: null },
      { type: 'Goalkeeper Saves', value: Math.round(rnd() * 5) }, { type: 'Total passes', value: passes },
      { type: 'Passes accurate', value: acc }, { type: 'Passes %', value: `${Math.round((acc / passes) * 100)}%` },
      { type: 'expected_goals', value: (0.4 + rnd() * 2).toFixed(2) }, { type: 'goals_prevented', value: Math.round((rnd() - 0.5) * 100) / 100 },
    ]
  }
  return {
    ...base,
    match: { ...m, updatedAt: '2026-11-19T04:17:22Z' },
    predictionHistory: m.prediction ? history[m.id] ?? [] : [],
    scorers: isFinished(m) ? scorersFor(m, matches.items) : { home: [], away: [] },
    comparison: { home: row(m.home.id), away: row(m.away.id) },
    headToHead: { matches: h2h, homeWins, draws: h2h.length - homeWins - awayWins, awayWins },
    unavailable: { home: absencesFor(m.home), away: absencesFor(m.away) },
    stats: isFinished(m) && m.id % 5 !== 0 ? { home: stat(0), away: stat(1), fetchedAt: '2026-11-19T01:00:00Z' } : null,
    modelScore: accuracy,
    vote: { ...v, total, open: isOpen(m) },
    result,
  }
}

// 관리자 화면 예측 대상: 결장 샘플이 걸린 예정 경기
function adminAbsences() {
  const custom = store.get('mock:absences', [])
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
  if ((m = p.match(/^\/api\/matches\/(\d+)\/lineups$/))) {
    const found = matches.items.find((x) => x.id === Number(m[1]))
    return found ? ok(lineupsFor(found, matches.items)) : notFound(p)
  }
  if ((m = p.match(/^\/api\/matches\/(\d+)\/players\/(\d+)$/))) {
    const found = matches.items.find((x) => x.id === Number(m[1]))
    const body = found && matchPlayer(found, Number(m[2]), TEAM_BY_ID, matches.items)
    return body ? ok(body) : notFound(p)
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
    return ok({ team, ...teamPlayers(team, matches.items), upcomingMatches: upcoming })
  }
  if ((m = p.match(/^\/api\/teams\/(\d+)\/season-stats$/))) {
    const team = TEAM_BY_ID[Number(m[1])]
    return team ? ok(teamSeasonStats(team, teams.items, matches.items)) : fail(404, 'Not Found', `Team ${m[1]} not found`)
  }
  if (p === '/api/players') {
    const sort = q.get('sort') ?? 'goals'
    if (!['goals', 'assists', 'points'].includes(sort)) return fail(400, 'Bad Request', 'sort must be one of goals, assists, points')
    return ok(playerRanking(teams.items, matches.items, sort, Number(q.get('limit') ?? 20)))
  }
  if (p === '/api/players/search') {
    const found = searchPlayers(q.get('q'), teams.items)
    return found.error ? fail(400, 'Bad Request', found.error) : ok({ items: found.items })
  }
  if (p === '/api/best-xi') return ok(bestXiIndex(teams.items, matches.items))
  if ((m = p.match(/^\/api\/best-xi\/rounds\/(\d+)$/))) {
    const r = Number(m[1])
    if (r < 1 || r > 38) return fail(400, 'Bad Request', 'round must be between 1 and 38')
    const body = bestXiRound(teams.items, matches.items, r)
    return body ? ok(body) : fail(404, 'Not Found', `Best XI for round ${r} not found`)
  }
  if (p === '/api/best-xi/selections') {
    const pos = q.get('position')
    if (pos && !['gkp', 'def', 'mid', 'fwd'].includes(pos)) return fail(400, 'Bad Request', 'position must be one of gkp, def, mid, fwd')
    return ok(bestXiSelections(teams.items, matches.items, pos, Number(q.get('limit') ?? 20)))
  }
  if ((m = p.match(/^\/api\/players\/(\d+)$/))) {
    const body = playerPage(Number(m[1]), TEAM_BY_ID, matches.items)
    return body ? ok(body) : notFound(p)
  }
  if (p === '/api/ratings') return ok(ratings)
  if (p === '/api/simulation') return ok(simulation)
  if ((m = p.match(/^\/api\/news\/([^/]+)\/click$/)) && method === 'POST') {
    const id = decodeURIComponent(m[1])
    NEWS_CLICKS[id] = (NEWS_CLICKS[id] ?? 0) + 1
    return { status: 204, body: null }
  }
  if (p === '/api/news') {
    // 백엔드 12-1~2 배포 예정과 같게: sort=views(최근 7일, 많이 눌린 순, clickCount) · q(제목·한국어 제목·요약)
    let items = newsSample(TEAM_BY_TLA).map((n) => ({ ...n, clickCount: n.clickCount + (NEWS_CLICKS[n.id] ?? 0) }))
    if (q.get('team')) items = items.filter((n) => n.teams.some((t) => t.id === Number(q.get('team'))))
    if (q.get('q')) {
      const word = q.get('q').toLowerCase()
      items = items.filter((n) => [n.title, n.titleKo, n.summaryKo].some((s) => s && s.toLowerCase().includes(word)))
    }
    if (q.get('sort') === 'views') {
      items = items
        .sort((a, b) => b.clickCount - a.clickCount)
    }
    const page = Number(q.get('page') ?? 0)
    const size = Number(q.get('size') ?? 8)
    if (size > 50) return fail(400, 'Bad Request', 'size must be <= 50')   // 백엔드와 같게
    return ok({ items: items.slice(page * size, page * size + size), page, size, hasNext: (page + 1) * size < items.length })
  }

  // ── 모델 ──
  if (p === '/api/predictions/accuracy') return ok(accuracy)
  if (p === '/api/predictions/performance') return ok(performance)
  if (p === '/api/meta/freshness') return ok(freshness)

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
    store.set('mock:absences', [...store.get('mock:absences', []), row])
    return ok(row)
  }
  return notFound(p)
}
