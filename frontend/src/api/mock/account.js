// mock: 회원 · 지갑(보유 포인트) · 예측 게임 포인트 걸기 · 꾸미기 상점
// 상태는 이 브라우저 localStorage에만 저장된다. 실제 서비스에서는 백엔드가 같은 규칙으로 처리해야 한다 (API_PROPOSAL.md)
import { store } from './store.js'
import { ITEM_BY_ID, SHOP_ITEMS } from './shopItems.js'
import { seeded } from './samples.js'
import { isFinished, isOpen, outcome } from '../../lib/rounds.js'
import { probOf, topOutcome } from '../../lib/prob.js'
import {
  CHECKIN_BONUS, MATCH_STAKES, MAX_MATCH_STAKE, SEASON_STAKES, SIGNUP_BONUS, WEEKLY_REFILL, oddsOf, payout,
} from '../../lib/points.js'

const ok = (body) => ({ status: 200, body })
const fail = (status, title, detail) => ({ status, body: { title, status, detail } })
const nowIso = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
const kstDay = (iso) => new Date(new Date(iso).getTime() + 9 * 3600000).toISOString().slice(0, 10)

export const PARTICIPANTS = 1203
const SAMPLE_NAMES = Array.from({ length: 40 }, (_, i) => `[닉네임 ${i + 1}]`)
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const PASSWORD_RE = /^(?=.*[A-Za-z])(?=.*\d).{8,}$/

// ── 저장 단위: 이메일별 ──
const accounts = () => store.get('accounts', {})
const session = () => store.get('session', null) // 로그인한 이메일
const userData = (email) =>
  store.get(`u:${email}`, { balance: 0, history: [], bets: {}, seasonBet: null, owned: [], equipped: {}, checkin: null, refillWeek: null })
const saveUser = (email, data) => store.set(`u:${email}`, data)

function addHistory(d, type, text, delta) {
  d.balance += delta
  d.history.unshift({ at: nowIso(), type, text, delta, balance: d.balance })
}

export function currentUser() {
  const email = session()
  const acc = email && accounts()[email]
  if (!acc) return null
  return { ...acc, admin: email.startsWith('admin') }
}

function publicMe(ctx) {
  const u = currentUser()
  if (!u) return null
  const d = settle(ctx, u.email)
  const equipped = Object.fromEntries(Object.entries(d.equipped).map(([cat, id]) => [cat, ITEM_BY_ID[id] ?? null]))
  const settled = Object.values(d.bets).filter((b) => b.status !== 'pending')
  return {
    email: u.email, nickname: u.nickname, admin: u.admin, teamId: u.teamId ?? null, team: ctx.TEAM_BY_ID[u.teamId] ?? null,
    createdAt: u.createdAt, equipped,
    stats: { bets: Object.keys(d.bets).length, hits: settled.filter((b) => b.status === 'won').length, settled: settled.length,
      bestOdds: settled.filter((b) => b.status === 'won').reduce((m, b) => Math.max(m, b.odds), 0) || null },
  }
}

// 끝난 경기에 건 포인트 정산 + 0P 주간 리필
function settle(ctx, email) {
  const d = userData(email)
  let changed = false
  for (const [id, b] of Object.entries(d.bets)) {
    if (b.status !== 'pending') continue
    const m = ctx.matches.find((x) => x.id === Number(id))
    if (!m || !isFinished(m)) continue
    const won = outcome(m) === b.choice
    b.status = won ? 'won' : 'lost'
    const label = `${m.home.nameKo} vs ${m.away.nameKo}`
    if (won) addHistory(d, 'win', `적중 · ${label} (${b.stake}P × ${b.odds.toFixed(2)})`, payout(b.stake, b.odds))
    else addHistory(d, 'lose', `빗나감 · ${label} (걸었던 ${b.stake}P)`, 0)
    changed = true
  }
  const pending = Object.values(d.bets).some((b) => b.status === 'pending')
  const week = mondayKey(new Date())
  if (d.balance < MATCH_STAKES[0] && !pending && d.refillWeek !== week && d.history.length) {
    addHistory(d, 'refill', '주간 기본 지급 (0P 회복)', WEEKLY_REFILL)
    d.refillWeek = week
    changed = true
  }
  if (changed) saveUser(email, d)
  return d
}

function mondayKey(date) {
  const kst = new Date(date.getTime() + 9 * 3600000)
  const day = (kst.getUTCDay() + 6) % 7
  kst.setUTCDate(kst.getUTCDate() - day)
  return kst.toISOString().slice(0, 10)
}

// 체험 계정: 시안과 같은 상태로 채운다 (발표·확인용)
function seedDemo(ctx) {
  const email = 'demo@eplplus.dev'
  const accs = accounts()
  accs[email] = { email, nickname: '체험 계정', teamId: 57, alerts: true, createdAt: '2026-10-02T03:00:00Z' }
  store.set('accounts', accs)
  const d = { balance: 0, history: [], bets: {}, seasonBet: null, owned: [], equipped: {}, checkin: null, refillWeek: null }
  const push = (iso, type, text, delta) => {
    d.balance += delta
    d.history.unshift({ at: iso, type, text, delta, balance: d.balance })
  }
  push('2026-10-02T03:00:00Z', 'signup', '가입 보상', SIGNUP_BONUS)
  // 끝난 경기 몇 개에 건 기록 (모델 확률로 만든 실제 배당)
  const done = ctx.matches.filter((m) => isFinished(m) && m.prediction).slice(-40)
  const rnd = seeded(77)
  done.forEach((m, i) => {
    if (i % 4) return
    const choice = rnd() < 0.6 ? topOutcome(m.prediction) : ['HOME', 'DRAW', 'AWAY'][Math.floor(rnd() * 3)]
    const stake = i % 8 ? 50 : 100
    const odds = oddsOf(probOf(m.prediction, choice))
    const label = `${m.home.nameKo} vs ${m.away.nameKo}`
    push(m.kickoffAt, 'bet', `픽 · ${label} 걸기`, -stake)
    const won = outcome(m) === choice
    push(m.kickoffAt.replace('T15', 'T18'), won ? 'win' : 'lose', won ? `적중 · ${label} (${stake}P × ${odds.toFixed(2)})` : `빗나감 · ${label} (걸었던 ${stake}P)`, won ? payout(stake, odds) : 0)
    d.bets[m.id] = { choice, stake, odds, status: won ? 'won' : 'lost', at: m.kickoffAt }
  })
  for (const day of ['2026-11-17', '2026-11-18', '2026-11-19']) push(`${day}T00:30:00Z`, 'checkin', '출석 보상', CHECKIN_BONUS)
  for (const id of ['e-hex', 'f-silver']) {
    const item = ITEM_BY_ID[id]
    if (d.balance >= item.price) {
      push('2026-11-19T10:00:00Z', 'shop', `꾸미기 상점 · ${item.name} 구매`, -item.price)
      d.owned.push(id)
      d.equipped[item.category] = id
    }
  }
  saveUser(email, d)
  store.set('session', email)
}

// ── 예측 게임 공통 ──
function roundMatches(ctx) {
  return ctx.gameRound().matches
}

function withOdds(m) {
  const p = m.prediction
  return { ...m, odds: p ? { home: oddsOf(p.pHome), draw: oddsOf(p.pDraw), away: oddsOf(p.pAway) } : null }
}

function seasonOptions(ctx) {
  const sorted = [...ctx.simulation.items].sort((a, b) => b.title - a.title)
  const top = sorted.slice(0, 4).map((r) => ({ teamId: r.team.id, team: r.team, p: r.title }))
  const rest = Math.max(1 - top.reduce((s, r) => s + r.p, 0), 0.001)
  return [...top, { teamId: 0, team: null, label: '그 외 팀', p: rest }].map((o) => ({ ...o, odds: oddsOf(o.p) }))
}

// 모델 기준선: 가입 보상에서 시작해 끝난 경기마다 자기 픽(가장 높은 확률)에 MODEL_STAKE를 걸었다고 계산
const MODEL_STAKE = 50
function modelPoints(ctx) {
  return ctx.matches
    .filter((m) => isFinished(m) && m.prediction)
    .reduce((sum, m) => {
      const pick = topOutcome(m.prediction)
      return sum - MODEL_STAKE + (pick === outcome(m) ? payout(MODEL_STAKE, oddsOf(probOf(m.prediction, pick))) : 0)
    }, SIGNUP_BONUS)
}

function leaderboard(ctx) {
  const model = modelPoints(ctx)
  const rnd = seeded(20261120)
  let pts = 6800
  const others = SAMPLE_NAMES.map((name) => {
    const row = { name, points: pts }
    pts -= Math.round(40 + rnd() * 220)
    return row
  })
  const me = currentUser()
  const myPoints = me ? settle(ctx, me.email).balance : null
  // 샘플 분포에서의 순위: 상위 10명은 표 그대로, 그 아래는 포인트가 적을수록 뒤로 (참여자 대부분이 1,000P 근처라고 가정)
  const rankOf = (pts) =>
    pts >= others[9].points
      ? others.filter((o) => o.points > pts).length + 1
      : Math.min(PARTICIPANTS, Math.max(11, Math.round(PARTICIPANTS * (1 - Math.min(Math.max(pts, 0), 6000) / 6000) * 0.9)))
  const modelRank = rankOf(model)
  return {
    participants: PARTICIPANTS,
    top: others.slice(0, 10).map((r, i) => ({ rank: i + 1, ...r })),
    model: { rank: modelRank, name: '모델 (기준선)', points: model, stake: MODEL_STAKE },
    me: me ? { rank: rankOf(myPoints), name: me.nickname, points: myPoints } : null,
    aboveModel: modelRank - 1,
  }
}

// ── 라우터 ──
export function accountRoutes(p, q, method, body, ctx) {
  const me = currentUser()
  const need = () => fail(401, 'Unauthorized', 'login required')

  // 회원
  if (p === '/api/auth/me') return me ? ok(publicMe(ctx)) : need()
  if (p === '/api/auth/nicknames/check') {
    const nick = String(q.get('nickname') ?? '').trim()
    const taken = SAMPLE_NAMES.includes(nick) || Object.values(accounts()).some((a) => a.nickname === nick)
    return ok({ nickname: nick, available: nick.length >= 2 && nick.length <= 12 && !taken })
  }
  if (p === '/api/auth/signup' && method === 'POST') {
    const email = String(body?.email ?? '').trim().toLowerCase()
    const nickname = String(body?.nickname ?? '').trim()
    const ag = body?.agreements ?? {}
    if (!EMAIL_RE.test(email)) return fail(400, 'Bad Request', 'email: invalid')
    if (!PASSWORD_RE.test(String(body?.password ?? ''))) return fail(400, 'Bad Request', 'password: 8+ chars with letters and digits')
    if (nickname.length < 2 || nickname.length > 12) return fail(400, 'Bad Request', 'nickname: 2-12 chars')
    if (!ag.age || !ag.terms || !ag.privacy) return fail(400, 'Bad Request', 'agreements: required items missing')
    const accs = accounts()
    if (accs[email]) return fail(409, 'Conflict', 'email: already registered')
    if (SAMPLE_NAMES.includes(nickname) || Object.values(accs).some((a) => a.nickname === nickname)) return fail(409, 'Conflict', 'nickname: taken')
    accs[email] = { email, nickname, teamId: body?.teamId ? Number(body.teamId) : null, alerts: Boolean(ag.alerts), createdAt: nowIso() }
    store.set('accounts', accs)
    const d = userData(email)
    addHistory(d, 'signup', '가입 보상', SIGNUP_BONUS)
    saveUser(email, d)
    store.set('session', email)
    return ok(publicMe(ctx))
  }
  if (p === '/api/auth/login' && method === 'POST') {
    const email = String(body?.email ?? '').trim().toLowerCase()
    // mock은 비밀번호를 저장·확인하지 않는다 (실제 서비스는 백엔드가 해시로 검증)
    if (!accounts()[email] || String(body?.password ?? '').length < 1) return fail(401, 'Unauthorized', 'invalid credentials')
    store.set('session', email)
    return ok(publicMe(ctx))
  }
  if (p === '/api/auth/demo' && method === 'POST') {
    seedDemo(ctx)
    return ok(publicMe(ctx))
  }
  if (p === '/api/auth/logout' && method === 'POST') {
    store.set('session', null)
    return ok({})
  }

  // 지갑
  if (p === '/api/me/wallet') {
    if (!me) return need()
    const d = settle(ctx, me.email)
    const pending = Object.entries(d.bets).filter(([, b]) => b.status === 'pending')
    const seasonPending = d.seasonBet && d.seasonBet.status === 'pending' ? d.seasonBet : null
    const staked = pending.reduce((s, [, b]) => s + b.stake, 0) + (seasonPending?.stake ?? 0)
    const potential = pending.reduce((s, [, b]) => s + payout(b.stake, b.odds), 0) + (seasonPending ? payout(seasonPending.stake, seasonPending.odds) : 0)
    const profit = d.history.filter((h) => ['bet', 'win', 'lose'].includes(h.type)).reduce((s, h) => s + h.delta, 0)
    return ok({ balance: d.balance, staked, potential, seasonProfit: profit, checkedInToday: d.checkin === kstDay(nowIso()),
      history: d.history.slice(0, 50) })
  }
  if (p === '/api/me/check-in' && method === 'POST') {
    if (!me) return need()
    const d = settle(ctx, me.email)
    const today = kstDay(nowIso())
    if (d.checkin === today) return fail(409, 'Conflict', 'check-in: already today')
    d.checkin = today
    addHistory(d, 'checkin', '출석 보상', CHECKIN_BONUS)
    saveUser(me.email, d)
    return ok({ balance: d.balance })
  }

  // 상점
  if (p === '/api/shop' && method === 'GET') {
    const d = me ? settle(ctx, me.email) : null
    return ok({
      balance: d?.balance ?? null,
      items: SHOP_ITEMS.map((i) => ({ ...i, owned: Boolean(d?.owned.includes(i.id)), equipped: d?.equipped[i.category] === i.id })),
    })
  }
  let m
  if ((m = p.match(/^\/api\/shop\/([\w-]+)\/purchase$/)) && method === 'POST') {
    if (!me) return need()
    const item = ITEM_BY_ID[m[1]]
    if (!item) return fail(404, 'Not Found', 'item not found')
    const d = settle(ctx, me.email)
    if (item.achievement) return fail(409, 'Conflict', 'item: achievement only')
    if (d.owned.includes(item.id)) return fail(409, 'Conflict', 'item: already owned')
    if (d.balance < item.price) return fail(409, 'Conflict', 'balance: insufficient')
    addHistory(d, 'shop', `꾸미기 상점 · ${item.name} 구매`, -item.price)
    d.owned.push(item.id)
    d.equipped[item.category] = item.id
    saveUser(me.email, d)
    return ok({ balance: d.balance, owned: d.owned, equipped: d.equipped })
  }
  if (p === '/api/me/equipped' && method === 'PUT') {
    if (!me) return need()
    const d = settle(ctx, me.email)
    const { category, itemId } = body ?? {}
    if (!['frame', 'emblem', 'title', 'name'].includes(category)) return fail(400, 'Bad Request', 'category: invalid')
    if (itemId && (!d.owned.includes(itemId) || ITEM_BY_ID[itemId]?.category !== category)) return fail(409, 'Conflict', 'item: not owned')
    if (itemId) d.equipped[category] = itemId
    else delete d.equipped[category]
    saveUser(me.email, d)
    return ok({ equipped: d.equipped })
  }

  // 예측 게임
  if (p === '/api/game' && method === 'GET') {
    const d = me ? settle(ctx, me.email) : null
    return ok({
      participants: PARTICIPANTS,
      round: { matchday: ctx.gameRound().matchday, matches: roundMatches(ctx).map(withOdds) },
      myBets: d ? Object.fromEntries(Object.entries(d.bets).filter(([, b]) => b.status === 'pending')) : {},
      seasonBet: d?.seasonBet ?? null,
      seasonOptions: seasonOptions(ctx),
      seasonDeadline: '2027-01-31T23:59:00Z',
      balance: d?.balance ?? null,
      rules: { stakes: MATCH_STAKES, maxStake: MAX_MATCH_STAKE, seasonStakes: SEASON_STAKES },
      leaderboard: leaderboard(ctx),
      stats: { lastRoundAverage: 5.1, lastRoundMatches: 10 },
    })
  }
  if (p === '/api/game/bets' && method === 'PUT') {
    if (!me) return need()
    const d = settle(ctx, me.email)
    const open = new Map(roundMatches(ctx).filter(isOpen).map((x) => [String(x.id), x]))
    const wanted = Object.entries(body?.bets ?? {})
    for (const [id, b] of wanted) {
      if (!open.has(id)) return fail(409, 'Conflict', `match ${id}: closed`)
      if (!['HOME', 'DRAW', 'AWAY'].includes(b?.choice)) return fail(400, 'Bad Request', 'choice must be HOME, DRAW or AWAY')
      if (!MATCH_STAKES.includes(Number(b?.stake))) return fail(400, 'Bad Request', `stake must be one of ${MATCH_STAKES.join(',')}`)
    }
    // 바뀐 픽만: 예전 건 포인트를 돌려주고 새로 건다
    const refund = wanted.reduce((s, [id]) => s + (d.bets[id]?.status === 'pending' ? d.bets[id].stake : 0), 0)
    const cost = wanted.reduce((s, [, b]) => s + Number(b.stake), 0)
    if (cost - refund > d.balance) return fail(409, 'Conflict', 'balance: insufficient')
    for (const [id, b] of wanted) {
      const x = open.get(id)
      const prev = d.bets[id]
      const odds = oddsOf(probOf(x.prediction, b.choice))
      if (prev?.status === 'pending' && prev.choice === b.choice && prev.stake === Number(b.stake)) continue
      const label = `${x.home.nameKo} vs ${x.away.nameKo}`
      if (prev?.status === 'pending') addHistory(d, 'refund', `픽 변경 · ${label} 건 포인트 반환`, prev.stake)
      addHistory(d, 'bet', `픽 · ${label} 걸기`, -Number(b.stake))
      d.bets[id] = { choice: b.choice, stake: Number(b.stake), odds, status: 'pending', at: nowIso() }
    }
    saveUser(me.email, d)
    return ok({ balance: d.balance, bets: d.bets })
  }
  if (p === '/api/game/season-bet' && method === 'PUT') {
    if (!me) return need()
    const d = settle(ctx, me.email)
    const opt = seasonOptions(ctx).find((o) => o.teamId === Number(body?.teamId))
    const stake = Number(body?.stake)
    if (!opt) return fail(400, 'Bad Request', 'teamId: invalid')
    if (!SEASON_STAKES.includes(stake)) return fail(400, 'Bad Request', `stake must be one of ${SEASON_STAKES.join(',')}`)
    const refund = d.seasonBet?.status === 'pending' ? d.seasonBet.stake : 0
    if (stake - refund > d.balance) return fail(409, 'Conflict', 'balance: insufficient')
    const name = opt.team?.nameKo ?? opt.label
    if (refund) addHistory(d, 'refund', '시즌 특별 예측 변경 · 건 포인트 반환', refund)
    addHistory(d, 'bet', `시즌 특별 예측 · ${name} 우승 걸기`, -stake)
    d.seasonBet = { teamId: opt.teamId, name, stake, odds: opt.odds, status: 'pending', at: nowIso() }
    saveUser(me.email, d)
    return ok({ balance: d.balance, seasonBet: d.seasonBet })
  }
  if (p === '/api/game/leaderboard') return ok(leaderboard(ctx))
  if (p === '/api/game/me') {
    if (!me) return need()
    const d = settle(ctx, me.email)
    const rows = Object.entries(d.bets)
      .map(([id, b]) => {
        const x = ctx.matches.find((mm) => mm.id === Number(id))
        return x && { match: x, ...b, payout: payout(b.stake, b.odds) }
      })
      .filter(Boolean)
      .sort((a, b) => b.match.kickoffAt.localeCompare(a.match.kickoffAt))
    const lb = leaderboard(ctx)
    return ok({ user: { nickname: me.nickname }, balance: d.balance, rank: lb.me?.rank ?? null, participants: PARTICIPANTS,
      bets: rows, seasonBet: d.seasonBet })
  }
  return null
}
