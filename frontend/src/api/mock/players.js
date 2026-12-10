// mock 전용 선수 샘플: 팀마다 가상의 선수 16명([선수 n])과 경기별 기록을 만들고,
// 거기서 팀 상세(startingXI·squad·unavailable·keyPlayers)·선수 페이지·라인업·선수 서랍 응답을 만든다.
// 모양은 docs/api/conventions.md와 5-examples.md(5단계)를 따른다. 숫자는 샘플이라 실제 선수와 무관하다
import { seeded } from './samples.js'

// n → [FPL 포지션, 공격 기여 가중치, 주전 여부]. 1~11이 주전, 12~15 교체, 16은 팀을 떠난 선수(u)
const ROSTER = [
  ['FWD', 0.30, true], ['MID', 0.22, true], ['FWD', 0.16, true], ['MID', 0.12, true], ['DEF', 0.05, true],
  ['DEF', 0.04, true], ['MID', 0.08, true], ['GKP', 0.002, true], ['DEF', 0.04, true], ['DEF', 0.04, true],
  ['MID', 0.05, true], ['FWD', 0.04, false], ['DEF', 0.02, false], ['MID', 0.03, false], ['GKP', 0, false],
  ['DEF', 0.01, false],
]
const LINES = ['GKP', 'DEF', 'MID', 'FWD']
const LINE_KEY = { GKP: 'gkp', DEF: 'def', MID: 'mid', FWD: 'fwd' }

// 결장 샘플 (관리자 화면 ABSENCES와 같은 선수): fpl = FPL status
const STATUS_SAMPLES = {
  'ARS:2': { status: 'i', news: 'Hamstring injury - Expected back 06 Dec', newsAddedAt: '2026-11-09T10:00:00Z', chanceOfPlayingNext: 0 },
  'NEW:5': { status: 'd', news: 'Knock - 75% chance of playing', newsAddedAt: '2026-11-17T18:30:00Z', chanceOfPlayingNext: 75 },
  'LEE:1': { status: 'i', news: 'Ankle injury - Unknown return date', newsAddedAt: '2026-11-12T09:00:00Z', chanceOfPlayingNext: 0 },
  'CHE:4': { status: 's', news: 'Suspended until 29 Nov', newsAddedAt: '2026-11-16T21:00:00Z', chanceOfPlayingNext: 0 },
  'MCI:6': { status: 'd', news: 'Illness - 50% chance of playing', newsAddedAt: '2026-11-18T12:00:00Z', chanceOfPlayingNext: 50 },
}
const GONE = { status: 'u', news: 'Joined another club on loan for the rest of the season', newsAddedAt: '2026-09-01T10:00:00Z', chanceOfPlayingNext: 0 }

// 12-01 선수 정보 샘플: 한글 이름(13번부터는 사전에 없음 → null), 등번호(14번 없음), 생년월일·나이(13번 없음), 국적(15번 없음). 사진은 샘플이라 모두 null(이니셜)
const NATS = [['England', '잉글랜드'], ['Spain', '스페인'], ['Brazil', '브라질'], ['France', '프랑스'], ['Netherlands', '네덜란드'], ['Norway', '노르웨이'], ['Portugal', '포르투갈']]
function infoFor(n) {
  const y = 1994 + ((n * 3) % 10)
  const birthDate = n === 13 ? null : `${y}-${String(1 + (n % 9)).padStart(2, '0')}-${String(10 + (n % 18)).padStart(2, '0')}`
  const [nationality, nationalityKo] = n === 15 ? [null, null] : NATS[n % NATS.length]
  return {
    nameKo: n <= 12 ? `[선수 ${n}]` : null, photoUrl: null, shirtNumber: n === 14 ? null : n,
    birthDate, age: birthDate ? 2026 - y - (birthDate.slice(5) > '12-01' ? 1 : 0) : null, nationality, nationalityKo,
  }
}
const lite = (p) => ({ nameKo: p.nameKo, photoUrl: p.photoUrl, shirtNumber: p.shirtNumber })
const full = (p) => ({ ...lite(p), birthDate: p.birthDate, age: p.age, nationality: p.nationality, nationalityKo: p.nationalityKo })

const r2 = (v) => Math.round(v * 100) / 100
const isFin = (m) => m.status === 'FINISHED'
const plays = (m, teamId) => m.home.id === teamId || m.away.id === teamId

/** 팀 선수 16명 (FPL 모양 + 내부 값 n·weight·starter) */
export function rosterFor(team) {
  return ROSTER.map(([pos, weight, starter], i) => {
    const n = i + 1
    // 홀수 id 팀은 3번 선수가 미드필더 → FPL 줄 구성 4-5-1 (미드필더 5명이면 화면이 두 줄로 나누는지 보려고)
    const position = n === 3 && team.id % 2 === 1 ? 'MID' : pos
    const s = n === 16 ? GONE : STATUS_SAMPLES[`${team.tla}:${n}`] ?? {}
    return {
      id: team.id * 100 + n, webName: `[선수 ${n}]`, position, n, weight, starter,
      status: s.status ?? 'a', news: s.news ?? '', newsAddedAt: s.newsAddedAt ?? null,
      chanceOfPlayingNext: s.chanceOfPlayingNext ?? null, ...infoFor(n),
    }
  })
}

/** 그 팀 끝난 경기마다 선수 기록 (0분은 저장하지 않음 = 백엔드와 같다). [{match, rows: Map(id → stats)}] 킥오프 순 */
function teamLogs(team, allMatches) {
  const roster = rosterFor(team)
  const finished = allMatches.filter((m) => isFin(m) && plays(m, team.id)).sort((a, b) => a.kickoffAt.localeCompare(b.kickoffAt))
  return finished.map((m, k) => {
    const rnd = seeded(m.id * 31 + team.id)
    const home = m.home.id === team.id
    const conceded = home ? m.awayScore : m.homeScore
    const scored = home ? m.homeScore : m.awayScore
    const teamXg = 0.8 + rnd() * 1.4
    const recent = k >= finished.length - 2 // 최근 2경기: 결장 중인 선수(i·s)는 빠짐
    const rows = new Map()
    roster.forEach((p) => {
      const out = (recent && (p.status === 'i' || p.status === 's')) || (p.status === 'u' && k >= 2) || p.n === 15
      let minutes = 0
      let started = false
      if (!out && p.starter) {
        started = true
        minutes = p.position === 'FWD' ? 60 + Math.round(rnd() * 30) : 90
      } else if (!out && rnd() < 0.45) {
        minutes = 10 + Math.round(rnd() * 25)
      }
      if (!minutes) return
      const f = minutes / 90
      const xg = r2(teamXg * p.weight * 0.62 * f * (0.5 + rnd()))
      const xa = r2(teamXg * p.weight * 0.38 * f * (0.5 + rnd()))
      rows.set(p.id, {
        started, minutes, goals: 0, assists: 0,
        yellowCards: rnd() < 0.08 ? 1 : 0, redCards: 0,
        saves: p.position === 'GKP' ? 1 + Math.round(rnd() * 4) : 0,
        bps: Math.round(8 + rnd() * 25), xg, xa,
        cleanSheet: conceded === 0 && minutes >= 60 && (p.position === 'GKP' || p.position === 'DEF'),
      })
    })
    // 실제 스코어만큼 골·도움을 나눠 준다 (공격 기여 가중치 × 출전 시간, 같은 경기면 같은 결과)
    const pool = roster.filter((p) => rows.has(p.id) && p.weight > 0)
    const pick = (exclude) => {
      const cands = pool.filter((p) => p.id !== exclude)
      const total = cands.reduce((a, p) => a + p.weight * rows.get(p.id).minutes, 0)
      let r = rnd() * total
      return cands.find((p) => (r -= p.weight * rows.get(p.id).minutes) <= 0) ?? cands[0]
    }
    for (let g = 0; g < (scored ?? 0) && pool.length > 1; g++) {
      const scorer = pick(null)
      rows.get(scorer.id).goals += 1
      if (rnd() < 0.7) rows.get(pick(scorer.id).id).assists += 1
    }
    // 평점 (12-05 API-Football games.rating 흉내): 25분 미만은 평점 없음(null). 다른 난수라 위 기록은 그대로
    const rr = seeded(m.id * 53 + team.id)
    rows.forEach((x) => {
      const v = 5.9 + rr() * 1.8 + x.goals * 0.7 + x.assists * 0.4 + (x.cleanSheet ? 0.3 : 0)
      x.rating = x.minutes < 25 ? null : Math.min(10, Math.round(v * 100) / 100)
    })
    return { match: m, rows }
  })
}

/** 경기 상세 scorers {home, away}: 골 넣은 선수 {id, webName, goals} (득점 많은 순 → 이름순). 명단에 없는 id는 뺀다 */
export function scorersFor(m, allMatches) {
  const side = (team) => {
    const log = teamLogs(team, allMatches).find(({ match }) => match.id === m.id)
    if (!log) return []
    const names = new Map(rosterFor(team).map((p) => [p.id, p]))
    return [...log.rows].filter(([id, s]) => s.goals > 0 && names.has(id))
      .map(([id, s]) => ({ id, webName: names.get(id).webName, goals: s.goals, nameKo: names.get(id).nameKo, photoUrl: null }))
      .sort((a, b) => b.goals - a.goals || a.webName.localeCompare(b.webName))
  }
  return { home: side(m.home), away: side(m.away) }
}

const logRow = (m, teamId, s) => ({
  matchId: m.id, matchday: m.matchday, kickoffAt: m.kickoffAt, status: m.status,
  opponent: m.home.id === teamId ? m.away : m.home, homeAway: m.home.id === teamId ? 'HOME' : 'AWAY',
  homeScore: m.homeScore, awayScore: m.awayScore, stats: publicStats(s), rating: s.rating ?? null,
})
// eslint-disable-next-line no-unused-vars
const publicStats = ({ cleanSheet, rating, ...s }) => s

/**
 * 선수별 합계와 비중 (팀원 정의 11-26, docs/api/conventions.md '핵심 선수와 기여 비중'을 따른다)
 * - 가중치: 그 팀 끝난 경기마다 w = 0.5^(age/10), age는 가장 늦은 경기가 0인 경기 수
 * - attShare = Σ w·(xg+xa) 비중, dfnShare = Σ w·pw·minutes 비중 (pw: GKP·DEF 1, MID 0.5, FWD 0)
 * - 합계(totals)는 가중치 없는 시즌 합 (표시용)
 */
function teamTotals(team, allMatches) {
  const roster = rosterFor(team)
  const logs = teamLogs(team, allMatches)
  const sum = new Map(roster.map((p) => [p.id, { appearances: 0, minutes: 0, starts: 0, goals: 0, assists: 0, cleanSheets: 0,
    yellowCards: 0, redCards: 0, saves: 0, xg: 0, xa: 0 }]))
  logs.forEach(({ rows }) => rows.forEach((s, id) => {
    const t = sum.get(id)
    t.appearances += 1
    t.minutes += s.minutes
    t.starts += s.started ? 1 : 0
    ;['goals', 'assists', 'yellowCards', 'redCards', 'saves', 'xg', 'xa'].forEach((k) => { t[k] += s[k] })
    t.cleanSheets += s.cleanSheet ? 1 : 0
  }))
  sum.forEach((t) => { t.xg = r2(t.xg); t.xa = r2(t.xa) })

  const order = [...logs].sort((a, b) => b.match.kickoffAt.localeCompare(a.match.kickoffAt) || b.match.id - a.match.id)
  const byId = new Map(roster.map((p) => [p.id, { att: 0, dfn: 0, min: 0 }]))
  const posOf = new Map(roster.map((p) => [p.id, p.position]))
  order.forEach(({ rows }, age) => {
    const w = 0.5 ** (age / 10)
    rows.forEach((s, id) => {
      const x = byId.get(id)
      if (!x) return
      x.att += w * ((s.xg ?? 0) + (s.xa ?? 0))
      x.dfn += w * (PW[posOf.get(id)] ?? 0) * s.minutes
      x.min += w * s.minutes
    })
  })
  const attAll = [...byId.values()].reduce((a, x) => a + x.att, 0)
  const dfnAll = [...byId.values()].reduce((a, x) => a + x.dfn, 0)
  const r4 = (v) => Math.round(v * 10000) / 10000
  const players = roster.map((p) => {
    const x = byId.get(p.id)
    return { ...p, totals: sum.get(p.id), weightedMinutes: x.min,
      attShareRaw: attAll ? x.att / attAll : null, dfnShareRaw: dfnAll ? x.dfn / dfnAll : null,
      attShare: attAll ? r4(x.att / attAll) : null, dfnShare: dfnAll ? r4(x.dfn / dfnAll) : null }
  })
  return { players, logs }
}

const PW = { GKP: 1, DEF: 1, MID: 0.5, FWD: 0 }

/** keyPlayers·shareRank 순서: 반올림 전 attShare + dfnShare 큰 순 → 가중 출전 시간 → webName → id */
const byShare = (a, b) =>
  ((b.attShareRaw ?? 0) + (b.dfnShareRaw ?? 0)) - ((a.attShareRaw ?? 0) + (a.dfnShareRaw ?? 0)) ||
  b.weightedMinutes - a.weightedMinutes || a.webName.localeCompare(b.webName) || a.id - b.id

const inSquad = (p) => p.status !== 'u' && p.status !== 'n'
const byMinutes = (a, b) => b.totals.minutes - a.totals.minutes || a.webName.localeCompare(b.webName)

// 시즌 주요 선발 평소 자리 샘플 (12-11, conventions '시즌 주요 선발' usualX·usualY): 줄별 기본 높이 + 흔들림, 선발 3경기 미만은 null.
// MID는 공격 기여 가중치가 크면 앞쪽(공격형 줄). 좌우는 팀·선수마다 섞어 선발 수 순서와 다르게 나오게 한다
const MID_ATTACK_WEIGHT = 0.1
function usualSample(team, p) {
  if ((p.totals.starts ?? 0) < 3) return { usualX: null, usualY: null }
  if (p.position === 'GKP') return { usualX: 0.5, usualY: 0 }
  const rnd = seeded(team.id * 97 + p.n * 13)
  const base = { DEF: 0.25, MID: p.weight >= MID_ATTACK_WEIGHT ? 0.75 : 0.5, FWD: 0.98 }[p.position]
  const r3 = (v) => Math.round(v * 1000) / 1000
  return { usualX: r3(0.1 + rnd() * 0.8), usualY: r3(Math.min(1, base - 0.03 + rnd() * 0.05)) }
}

/** 팀 상세의 선수 부분 {startingXI, squad, unavailable, keyPlayers} */
export function teamPlayers(team, allMatches) {
  const { players, logs } = teamTotals(team, allMatches)
  const squadList = players.filter(inSquad)
  const squad = Object.fromEntries(LINES.map((l) => [LINE_KEY[l], squadList.filter((p) => p.position === l).sort(byMinutes)
    .map((p) => ({ id: p.id, webName: p.webName, position: p.position, status: p.status, chanceOfPlayingNext: p.chanceOfPlayingNext,
      starts: p.totals.starts, minutes: p.totals.minutes, ...full(p) }))]))
  const unavailable = squadList.filter((p) => ['i', 's', 'd'].includes(p.status)).sort(byMinutes)
    .map((p) => ({ id: p.id, webName: p.webName, position: p.position, status: p.status, news: p.news, newsAddedAt: p.newsAddedAt,
      chanceOfPlayingNext: p.chanceOfPlayingNext, attShare: p.attShare, dfnShare: p.dfnShare, nameKo: p.nameKo, photoUrl: p.photoUrl }))
  // keyPlayers 최대 6명 (11-27): 스쿼드(u·n 제외, GK·부상 포함)를 위 순서로
  const keyPlayers = [...squadList].sort(byShare).slice(0, 6)
    .map((p) => ({ id: p.id, webName: p.webName, position: p.position, status: p.status, chanceOfPlayingNext: p.chanceOfPlayingNext,
      xg: p.totals.xg, xa: p.totals.xa, attShare: p.attShare, dfnShare: p.dfnShare, photoUrl: p.photoUrl, nameKo: p.nameKo }))

  // 시즌 주요 선발: 경기별 선발 줄 구성 중 가장 많은 것 + 포지션마다 선발 수·출전 시간 순 (StartingXiCalculator 흉내)
  const configs = logs.map(({ rows }) => {
    const xi = players.filter((p) => rows.get(p.id)?.started)
    const c = (l) => xi.filter((p) => p.position === l).length
    return xi.length === 11 && c('GKP') === 1 ? `${c('DEF')}-${c('MID')}-${c('FWD')}` : null
  }).filter(Boolean)
  const counts = configs.reduce((o, c) => ({ ...o, [c]: (o[c] ?? 0) + 1 }), {})
  const best = Object.keys(counts).sort((a, b) => counts[b] - counts[a] || configs.lastIndexOf(b) - configs.lastIndexOf(a))[0]
  const lineConfig = best ?? '4-3-3'
  const need = { GKP: 1, ...Object.fromEntries(['DEF', 'MID', 'FWD'].map((l, i) => [l, Number(lineConfig.split('-')[i])])) }
  const lines = Object.fromEntries(LINES.map((l) => [LINE_KEY[l], squadList.filter((p) => p.position === l)
    .sort((a, b) => b.totals.starts - a.totals.starts || byMinutes(a, b)).slice(0, need[l])
    .map((p) => ({ id: p.id, webName: p.webName, position: p.position, status: p.status, starts: p.totals.starts, minutes: p.totals.minutes, ...lite(p),
      ...usualSample(team, p) }))]))
  const startingXI = { basis: best ? 'fpl-starts' : 'default', formation: null, lineConfig,
    configMatches: best ? counts[best] : 0, matchCount: configs.length, lines }
  return { startingXI, squad, unavailable, keyPlayers, transfers: transfersOfTeam(team, players) }
}

// ── 이적(위키백과)·경력(위키데이터) 샘플 (12-01) ──
const WIKI = 'https://en.wikipedia.org/w/index.php?title=List_of_English_football_transfers_summer_2026&oldid=1'
const side = (team, name) => ({ team: team ?? null, name: team ? team.shortName ?? name : name })

/** 팀 상세 transfers {window, in, out}: 들어온 선수 2명(이적·임대) + 짝 없는 선수 1명, 나간 선수 2명 */
function transfersOfTeam(team, players) {
  const by = (n) => players.find((p) => p.n === n)
  const pl = (p) => ({ id: p.id, webName: p.webName, nameKo: p.nameKo, photoUrl: p.photoUrl })
  const row = (date, type, p, playerName, other, fee, feeType, loanEndDate = null) =>
    ({ date, type, player: p ? pl(p) : null, playerName, team: side(null, other), fee, feeType, loanEndDate, sourceUrl: WIKI })
  return {
    window: '2026-06',
    in: [
      row('2026-08-14', 'transfer', by(7), 'Example Seven', '[구단 이름]', '£52m', 'amount'),
      row('2026-07-30', 'loan', by(14), 'Example Fourteen', '[구단 이름]', null, null, '2027-06-30'),
      row('2026-07-01', 'transfer', null, '[선수 이름 원문]', '[구단 이름]', 'Free', 'free'),
    ],
    out: [
      row('2026-08-22', 'transfer', null, '[선수 이름 원문]', '[구단 이름]', 'Undisclosed', 'undisclosed'),
      row('2026-07-10', 'loan', by(16), 'Example Sixteen', '[구단 이름]', null, null, null),
    ],
  }
}

/** 선수 페이지 transfers·career: 짝수 번호 선수만 샘플이 있고, 홀수는 [] (짝 없는 선수) */
function historyOf(p, team) {
  if (p.n % 2 === 1) return { transfers: [], career: [] }
  const ours = { team, name: team.shortName }
  const transfers = [
    { date: '2025-07-15', window: '2025-06', type: 'transfer', from: side(null, 'Example Town'), to: ours, fee: '£45m', feeType: 'amount', loanEndDate: null, sourceUrl: WIKI },
    { date: '2026-01-20', window: '2026-01', type: 'loan', from: ours, to: side(null, 'Example City'), fee: null, feeType: null, loanEndDate: null, sourceUrl: WIKI.replace('summer_2026', '2025–26_winter') },
  ].sort((a, b) => b.date.localeCompare(a.date))
  const c = (fromYear, toYear, teamName, o = {}) => ({ fromYear, toYear, team: null, teamName, teamNameKo: null, loan: false, youth: false, current: false, ...o })
  const career = [
    c(2015, 2017, 'Example Town U21', { youth: true }),
    c(2017, 2025, 'Example Town F.C.', { teamNameKo: '예시 타운' }),
    c(2019, 2019, 'Example City F.C.', { loan: true }),
    c(2025, null, team.name, { team, teamNameKo: team.nameKo, current: true }),
  ]
  return { transfers, career }
}

/** seasonStats 끝의 averageRating(평점 있는 경기 단순 평균, 소수 둘째 자리)·ratedMatches (12-05) */
function ratingSummary(matchLog) {
  const rs = matchLog.map((g) => g.rating).filter((r) => r != null)
  return { averageRating: rs.length ? Math.round((rs.reduce((a, b) => a + b, 0) / rs.length) * 100) / 100 : null, ratedMatches: rs.length }
}

/** 선수 페이지 {player, seasonStats, upcoming, matchLog} 또는 null */
export function playerPage(id, teamsById, allMatches) {
  const team = teamsById[Math.floor(id / 100)]
  if (!team) return null
  const { players, logs } = teamTotals(team, allMatches)
  const p = players.find((x) => x.id === id)
  if (!p) return null
  const ranked = players.filter(inSquad).sort(byShare)
  const shareRank = inSquad(p) && (p.attShare != null || p.dfnShare != null) ? ranked.findIndex((x) => x.id === p.id) + 1 : null
  const matchLog = logs.filter(({ rows }) => rows.has(id)).map(({ match, rows }) => logRow(match, team.id, rows.get(id)))
  const upcoming = allMatches.filter((m) => !isFin(m) && plays(m, team.id)).slice(0, 5)
  return {
    player: { id: p.id, webName: p.webName, position: p.position, team, status: p.status, news: p.news, newsAddedAt: p.newsAddedAt,
      chanceOfPlayingNext: p.chanceOfPlayingNext, photoUrl: p.photoUrl, attShare: p.attShare, dfnShare: p.dfnShare, shareRank, ...full(p) },
    seasonStats: { ...p.totals, ...ratingSummary(matchLog) },
    upcoming,
    matchLog,
    ...historyOf(p, team),
  }
}

// ── 라인업 ──
const slot = (p, line, order, extra = {}) => ({ id: p?.id ?? null, webName: p?.webName ?? null, position: p?.position ?? null,
  line, order, grid: null, badge: null, inPredicted: null, nameKo: p?.nameKo ?? null, photoUrl: null, shirtNumber: p?.shirtNumber ?? null, ...extra })

/** 예상 선발(rule-v1 흉내): 주전 11명, 결장(i·s)은 같은 포지션 교체 선수로. 출전 불투명(d)은 남기고 badge */
function predictedXi(team) {
  const roster = rosterFor(team).filter(inSquad)
  const bench = roster.filter((p) => !p.starter && p.n !== 15)
  const xi = roster.filter((p) => p.starter).map((p) => {
    if (p.status !== 'i' && p.status !== 's') return p
    const sub = bench.find((b) => b.position === p.position)
    if (!sub) return null // 같은 포지션 후보가 없으면 비운다 (rule-v1과 같다)
    bench.splice(bench.indexOf(sub), 1)
    return sub
  }).filter(Boolean)
  return LINES.flatMap((l) => xi.filter((p) => p.position === l).sort((a, b) => a.id - b.id)
    .map((p, i) => slot(p, l, i + 1, { badge: p.status === 'd' ? 'doubtful' : null })))
}

/** 공식·실제 선발: 예상에서 2명이 바뀌고 1자리는 선수 매핑 실패(id null). grid = "행:열" (행 1 = GK, 열 1 = 그 팀 왼쪽) */
function confirmedXi(team, predicted, split) {
  const roster = rosterFor(team)
  const inXi = new Set(predicted.map((s) => s.id))
  const spare = (pos) => roster.find((p) => p.position === pos && !inXi.has(p.id) && p.status === 'a' && p.n !== 15)
  const changes = { MID: spare('MID'), DEF: spare('DEF') }
  const used = new Set()
  const xi = predicted.map((s) => {
    const sw = changes[s.line]
    if (sw && !used.has(s.line) && s.order === 2) {
      used.add(s.line)
      return { ...s, id: sw.id, webName: sw.webName, position: sw.position, inPredicted: false, ...lite(sw) }
    }
    return { ...s, inPredicted: true }
  })
  const fwd = xi.filter((s) => s.line === 'FWD')
  if (fwd.length) Object.assign(fwd[fwd.length - 1], { id: null, webName: null, position: null, inPredicted: null, nameKo: null, photoUrl: null, shirtNumber: null })
  // 행 나누기: 미드필더를 split(예: [2, 3])로 나누면 4-2-3-1처럼 행이 5개
  const rows = [['GKP'], ['DEF'], ...(split ? split.map(() => ['MID']) : [['MID']]), ['FWD']]
  let midDone = 0
  const mids = xi.filter((s) => s.line === 'MID')
  const grid = new Map()
  rows.forEach((r, k) => {
    let list
    if (r[0] === 'MID' && split) {
      list = mids.slice(midDone, midDone + split[k - 2])
      midDone += split[k - 2]
    } else list = xi.filter((s) => s.line === r[0])
    list.forEach((s, i) => grid.set(s, `${k + 1}:${list.length - i}`)) // 열 1 = 왼쪽: order가 클수록 왼쪽에 둔다
  })
  const players = xi.map((s) => ({ ...s, badge: null, grid: grid.get(s) }))
  const c = (l) => xi.filter((s) => s.line === l).length
  const formation = split ? `${c('DEF')}-${split.join('-')}-${c('FWD')}` : `${c('DEF')}-${c('MID')}-${c('FWD')}`
  return { players, formation, hitCount: players.filter((s) => s.inPredicted === true).length }
}

/** 경기 라인업 {home, away}. 끝난 경기는 actual, 다음 라운드는 predicted(첫 경기 홈팀만 official 샘플), 그 밖은 null */
export function lineupsFor(m, allMatches) {
  const nextRound = Math.min(...allMatches.filter((x) => !isFin(x)).map((x) => x.matchday))
  const firstNext = allMatches.filter((x) => x.matchday === nextRound).sort((a, b) => a.kickoffAt.localeCompare(b.kickoffAt))[0]
  const side = (team) => {
    const predicted = predictedXi(team)
    const mids = predicted.filter((s) => s.line === 'MID').length
    const split = mids >= 5 ? [2, mids - 2] : null
    if (isFin(m) || (firstNext && m.id === firstNext.id && team.id === m.home.id)) {
      const kind = isFin(m) ? 'actual' : 'official'
      const c = confirmedXi(team, predicted, split)
      // 평점: 그 경기 기록이 있는 선수만 (끝난 경기), 나머지 null (12-05)
      const rows = isFin(m) ? teamLogs(team, allMatches).find(({ match }) => match.id === m.id)?.rows : null
      return { team, kind, formation: c.formation, method: 'api-football', hitCount: c.hitCount,
        available: ['predicted', kind], players: c.players.map((x) => ({ ...x, rating: rows?.get(x.id)?.rating ?? null })) }
    }
    if (m.matchday !== nextRound) return null
    return { team, kind: 'predicted', formation: null, method: 'rule-v1', hitCount: null, available: ['predicted'],
      players: predicted.map((x) => ({ ...x, rating: null })) }
  }
  return { home: side(m.home), away: side(m.away) }
}

/** 라인업 선수 서랍 {player, thisMatch, recent} 또는 null(두 팀 선수가 아니면 404) */
export function matchPlayer(m, playerId, teamsById, allMatches) {
  const team = teamsById[Math.floor(playerId / 100)]
  if (!team || (team.id !== m.home.id && team.id !== m.away.id)) return null
  const { players, logs } = teamTotals(team, allMatches)
  const p = players.find((x) => x.id === playerId)
  if (!p) return null
  const own = logs.find(({ match }) => match.id === m.id)?.rows.get(playerId)
  const recent = logs.filter(({ match, rows }) => match.kickoffAt < m.kickoffAt && rows.has(playerId))
    .slice(-5).reverse().map(({ match, rows }) => logRow(match, team.id, rows.get(playerId)))
  return {
    player: { id: p.id, webName: p.webName, position: p.position, team, status: p.status, news: p.news, chanceOfPlayingNext: p.chanceOfPlayingNext, ...full(p) },
    thisMatch: own ? publicStats(own) : null,
    recent,
  }
}

// ── 선수 순위 (GET /api/players?sort=goals|assists|points&limit=) ──
/** {items: [{rank, id, webName, position, team, goals, assists, points, minutes, nameKo, photoUrl}]}. points = 골 + 도움.
 * 기준값 큰 순 → 출전 시간 적은 순 → webName. rank는 공동 순위 (1, 1, 3) */
export function playerRanking(teamList, allMatches, sort = 'goals', limit = 20) {
  const all = teamList.flatMap((team) => teamTotals(team, allMatches).players.filter((p) => p.totals.minutes > 0).map((p) => ({
    id: p.id, webName: p.webName, position: p.position, team, goals: p.totals.goals, assists: p.totals.assists,
    points: p.totals.goals + p.totals.assists, minutes: p.totals.minutes, nameKo: p.nameKo, photoUrl: p.photoUrl,
  })))
  all.sort((a, b) => b[sort] - a[sort] || a.minutes - b.minutes || a.webName.localeCompare(b.webName))
  return { items: all.slice(0, limit).map((x, i, list) => ({ rank: list.findIndex((y) => y[sort] === x[sort]) + 1, ...x })) }
}

// ── 베스트 11 (FPL 라운드 드림팀 흉내, 12-05) ──
const GOAL_PTS = { GKP: 6, DEF: 6, MID: 5, FWD: 4 }
const CS_PTS = { GKP: 4, DEF: 4, MID: 1, FWD: 0 }
const fplPoints = (pos, s) => (s.minutes >= 60 ? 2 : 1) + s.goals * GOAL_PTS[pos] + s.assists * 3 + (s.cleanSheet ? CS_PTS[pos] : 0) +
  Math.floor((s.saves ?? 0) / 3) - s.yellowCards

// 평소 자리 흉내 (12-09 usualX·usualY): 로스터 번호 n → 4-4-2 실제 grid를 정규화한 값 (x 0 = 그 팀 왼쪽, y 0 = 골키퍼).
// 3번이 미드필더인 팀(홀수 id)은 공격형 미드필더 자리. 그 라운드까지 선발 3경기 미만이면 null (백엔드와 같다)
// 화면(lib/bestXi.js)은 usualX를 같은 줄 안 좌우 순서에만, usualY를 MID 줄 나누기에만 쓴다 (좌표로 그대로 쓰지 않는다)
const USUAL = {
  1: [0.75, 1], 3: [0.25, 1], 2: [0.875, 0.667], 4: [0.375, 0.5], 7: [0.625, 0.5], 11: [0.125, 0.667],
  5: [0.125, 0.333], 6: [0.375, 0.333], 9: [0.625, 0.333], 10: [0.875, 0.333], 8: [0.5, 0],
}
function usualFor(p, logs, round) {
  const starts = logs.filter(({ match, rows }) => match.matchday <= round && rows.get(p.id)?.started).length
  const at = p.n === 3 && p.position === 'MID' ? [0.5, 0.75] : USUAL[p.n]
  return starts >= 3 && at ? { usualX: at[0], usualY: at[1] } : { usualX: null, usualY: null }
}

/** 평점 흉내 (12-09 rating): 그 라운드 경기 평점 평균(소수 첫째 자리), 25분 미만만 뛰었거나 짝 없는 선수(팀 id + n이 9의 배수)는 null */
function roundRating(p, team, rows) {
  if ((team.id + p.n) % 9 === 0) return null
  const rs = rows.map((r) => r.rating).filter((r) => r != null)
  return rs.length ? Math.round((rs.reduce((a, r) => a + r, 0) / rs.length) * 10) / 10 : null
}

/** 라운드마다 FPL 점수 상위로 GKP 1 · DEF 3~5 · MID 2~5 · FWD 1~3 (11명) */
function bestXiRounds(teamList, allMatches) {
  const done = [...new Set(allMatches.map((m) => m.matchday))]
    .filter((r) => allMatches.filter((m) => m.matchday === r).every(isFin)).sort((a, b) => a - b)
  const logsByTeam = teamList.map((team) => ({ team, roster: rosterFor(team), logs: teamLogs(team, allMatches) }))
  return done.map((round) => {
    const cands = logsByTeam.flatMap(({ team, roster, logs }) => logs.filter(({ match }) => match.matchday === round)
      .flatMap(({ rows }) => roster.filter((p) => rows.has(p.id)).map((p) => ({ p, team, points: fplPoints(p.position, rows.get(p.id)),
        rating: roundRating(p, team, [rows.get(p.id)]), ...usualFor(p, logs, round) }))))
      .sort((a, b) => b.points - a.points || a.p.id - b.p.id)
    const MIN = { GKP: 1, DEF: 3, MID: 2, FWD: 1 }
    const MAX = { GKP: 1, DEF: 5, MID: 5, FWD: 3 }
    const pickN = (pos, n) => cands.filter((c) => c.p.position === pos).slice(0, n)
    const xi = LINES.flatMap((l) => pickN(l, MIN[l]))
    const rest = cands.filter((c) => !xi.includes(c))
    for (const c of rest) {
      if (xi.length >= 11) break
      if (xi.filter((x) => x.p.position === c.p.position).length < MAX[c.p.position]) xi.push(c)
    }
    xi.sort((a, b) => LINES.indexOf(a.p.position) - LINES.indexOf(b.p.position) || b.points - a.points)
    const c = (l) => xi.filter((x) => x.p.position === l).length
    const row = (x) => ({ points: x.points, id: x.p.id, webName: x.p.webName, nameKo: x.p.nameKo, position: x.p.position, team: x.team,
      photoUrl: x.p.photoUrl, shirtNumber: x.p.shirtNumber })
    const pick = (x) => ({ ...row(x), rating: x.rating, usualX: x.usualX, usualY: x.usualY })
    const top = [...xi].sort((a, b) => b.points - a.points)[0]
    const firstKick = allMatches.filter((m) => m.matchday === round).map((m) => m.kickoffAt).sort()[0]
    return { season: '2026/27', round, basis: 'fpl-round-points', deadlineAt: firstKick, formation: `${c('DEF')}-${c('MID')}-${c('FWD')}`,
      totalPoints: xi.reduce((a, x) => a + x.points, 0), topPlayer: row(top), players: xi.map((x, i) => ({ slot: i + 1, ...pick(x) })) }
  })
}

/** GET /api/best-xi → {season, basis, rounds, latest} */
export function bestXiIndex(teamList, allMatches) {
  const rounds = bestXiRounds(teamList, allMatches)
  return { season: '2026/27', basis: 'fpl-round-points', rounds: rounds.map((r) => r.round), latest: rounds[rounds.length - 1] ?? null }
}

/** GET /api/best-xi/rounds/{round} → 그 라운드 또는 null(404) */
export const bestXiRound = (teamList, allMatches, round) => bestXiRounds(teamList, allMatches).find((r) => r.round === round) ?? null

/** GET /api/best-xi/selections?position=&limit= → {items: [{rank, selections, points, lastRound, ...선수}]} */
export function bestXiSelections(teamList, allMatches, position, limit = 20) {
  const by = new Map()
  bestXiRounds(teamList, allMatches).forEach((r) => r.players.forEach((x) => {
    if (position && LINE_KEY[x.position] !== position) return
    const o = by.get(x.id) ?? { selections: 0, points: 0, lastRound: 0, x }
    o.selections += 1
    o.points += x.points
    o.lastRound = r.round
    o.x = x
    by.set(x.id, o)
  }))
  const list = [...by.values()].sort((a, b) => b.selections - a.selections || b.points - a.points || a.x.webName.localeCompare(b.x.webName) || a.x.id - b.x.id)
    .slice(0, limit)
  return { items: list.map((o) => ({ rank: list.findIndex((y) => y.selections === o.selections) + 1, selections: o.selections, points: o.points,
    lastRound: o.lastRound, id: o.x.id, webName: o.x.webName, nameKo: o.x.nameKo, position: o.x.position, team: o.x.team,
    photoUrl: o.x.photoUrl, shirtNumber: o.x.shirtNumber })) }
}
