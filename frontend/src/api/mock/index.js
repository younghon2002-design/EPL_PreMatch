// mock 모드용 가짜 응답. 모양은 docs/api 예시와 같다
// - matches·standings·teams: 26/27 실제 경기 결과와 모델 예측(11-19)으로 만든 값. 경기 id·라운드는 mock 전용
// - 경기 상세·팀 상세·뉴스·모델 성적·수집 시각: docs/api 예시 응답을 바탕으로 팀·경기만 바꿔 끼운다
import matches from './matches.json'
import standings from './standings.json'
import teams from './teams.json'
import news from './news.json'
import freshness from './freshness.json'
import teamDetail from './team-detail.json'
import accuracy from './accuracy.json'
import detailFinished from './match-detail-finished.json'
import detailScheduled from './match-detail-scheduled.json'

const ok = (body) => ({ status: 200, body })
const fail = (status, title, detail) => ({ status, body: { title, status, detail } })
const notFound = (path) => fail(404, 'Not Found', `${path} not found`)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

// 투표 집계 (새로고침하면 초기화)
const votes = new Map()

function matchDetail(m) {
  const base = m.status === 'FINISHED' ? detailFinished : detailScheduled
  const row = (teamId) => standings.items.find((r) => r.team.id === teamId) ?? null
  const v = votes.get(m.id) ?? { home: 0, draw: 0, away: 0 }
  return {
    ...base,
    match: { ...m, updatedAt: '2026-11-19T04:17:22Z' },
    scorers: { home: [], away: [] },
    comparison: { home: row(m.home.id), away: row(m.away.id) },
    headToHead: { matches: [], homeWins: 0, draws: 0, awayWins: 0 },
    unavailable: { home: [], away: [] },
    stats: null,
    modelScore: accuracy,
    vote: { ...v, total: v.home + v.draw + v.away, open: m.status === 'SCHEDULED' || m.status === 'TIMED' },
    result: null,
  }
}

export async function mockFetch(path, { method = 'GET', body } = {}) {
  await sleep(150)
  const url = new URL(path, 'http://mock')
  const p = url.pathname
  const q = url.searchParams
  let m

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
    if (found.status !== 'SCHEDULED' && found.status !== 'TIMED') return fail(409, 'Conflict', `Voting is closed: match status is ${found.status}`)
    const v = votes.get(found.id) ?? { home: 0, draw: 0, away: 0 }
    v[key] += 1
    votes.set(found.id, v)
    return ok({ ...v, total: v.home + v.draw + v.away })
  }
  if (p === '/api/standings') return ok(standings)
  if (p === '/api/teams') return ok(teams)
  if ((m = p.match(/^\/api\/teams\/(\d+)$/))) {
    const team = teams.items.find((t) => t.id === Number(m[1]))
    if (!team) return notFound(p)
    const upcoming = matches.items
      .filter((x) => x.status !== 'FINISHED' && (x.home.id === team.id || x.away.id === team.id))
      .slice(0, 5)
    return ok({ ...teamDetail, team, upcomingMatches: upcoming })
  }
  if (p === '/api/news') return ok(news)
  if (p === '/api/predictions/accuracy') return ok(accuracy)
  if (p === '/api/meta/freshness') return ok(freshness)
  return notFound(p)
}
