// C1: 프로필(닉네임) · 보유 포인트 · 예측 게임 · 치장 · 알림 설정을 이 브라우저(localStorage)에서 처리한다
// 백엔드 없이 동작하고, 응답 모양은 C2 서버 API와 같다 (frontend/API_PROPOSAL.md 4절).
// C2가 열리면(VITE_GAME_SERVER=on) 이 파일 대신 서버가 같은 규칙으로 계산한다: 예측·정산·순위는 서버만 믿는다
import { store } from './store.js'
import { ITEM_BY_ID, SHOP_CATEGORIES, SHOP_ITEMS } from './shopItems.js'
import { itemLabel } from '../../lib/cosmetics.js'
import { isFinished, isOpen, outcome } from '../../lib/rounds.js'
import { probOf, topOutcome } from '../../lib/prob.js'
import {
  CHECKIN_BONUS, DEFAULT_STAKE, MATCH_STAKE_STEP, MAX_MATCH_STAKE, MIN_MATCH_STAKE, REFILL_BELOW, SEASON_MAX_MULTIPLIER, SIGNUP_BONUS, WEEKLY_REFILL,
  comboMultiplierOf, isMatchStake, multiplierOf, payout, seasonMultiplierOf,
} from '../../lib/points.js'
import { MODEL_NAME } from '../../lib/model.js'

const ok = (body) => ({ status: 200, body })
const fail = (status, title, detail) => ({ status, body: { title, status, detail } })
const nowIso = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
const kstDay = (iso) => new Date(new Date(iso).getTime() + 9 * 3600000).toISOString().slice(0, 10)

const NICK_MIN = 2
const NICK_MAX = 12
const emptyData = () => ({ balance: 0, history: [], picks: {}, combos: {}, seasonPick: null, owned: [], equipped: {}, checkin: null, refillWeek: null })

// ── 저장 단위: 닉네임별 (이 브라우저 안에서만 유일) ──
const profiles = () => store.get('profiles', {})
const session = () => store.get('session', null)
const userData = (nick) => ({ ...emptyData(), ...store.get(`u:${nick}`, {}) })
const saveUser = (nick, data) => store.set(`u:${nick}`, data)

function addHistory(d, type, text, delta, at = nowIso()) {
  d.balance += delta
  d.history.unshift({ at, type, text, delta, balance: d.balance })
}

/** 지금 이 브라우저에서 쓰는 프로필 (없으면 null) */
export function currentProfile(ctx) {
  const nick = session()
  const p = nick && profiles()[nick]
  if (!p) return null
  // 관리자 화면은 서버 권한이 필요하다. mock에서만 닉네임 admin…을 관리자로 본다
  return { ...p, admin: Boolean(ctx?.mock) && nick.toLowerCase().startsWith('admin') }
}

const label = (m) => `${m.home.nameKo} vs ${m.away.nameKo}`

/** 끝난 경기의 예측 정산 + 0P 주간 지급 */
function settle(ctx, nick) {
  const d = userData(nick)
  let changed = false
  for (const [id, b] of Object.entries(d.picks)) {
    if (b.status !== 'pending') continue
    const m = ctx.matches.find((x) => x.id === Number(id))
    if (!m || !isFinished(m)) continue
    const won = outcome(m) === b.choice
    b.status = won ? 'won' : 'lost'
    changed = true
    // 조합에 든 경기는 상태만 (돈은 아래에서 조합 단위로)
    if (b.combo) continue
    if (won) addHistory(d, 'win', `적중 · ${label(m)} (${b.stake}P × ${b.multiplier.toFixed(2)})`, payout(b.stake, b.multiplier))
    else addHistory(d, 'miss', `빗나감 · ${label(m)} (참여 ${b.stake}P)`, 0)
    changed = true
  }
  // 조합 (12-19, 서버 SettlementService와 같은 규칙): 하나라도 틀리면 빗나감, 모두 맞으면 참여 포인트 × 조합 배수
  for (const [cid, c] of Object.entries(d.combos ?? {})) {
    if (c.status !== 'pending') continue
    const legs = Object.values(d.picks).filter((b) => String(b.combo) === cid)
    const lost = legs.some((b) => b.status === 'lost')
    if (!lost && legs.some((b) => b.status === 'pending')) continue
    c.status = lost ? 'lost' : 'won'
    if (lost) addHistory(d, 'miss', `조합 빗나감 · ${legs.length}경기 (참여 ${c.stake}P)`, 0)
    else addHistory(d, 'win', `조합 적중 · ${legs.length}경기 (${c.stake}P × ${c.multiplier.toFixed(2)})`, payout(c.stake, c.multiplier))
    for (const b of legs) b.comboStatus = c.status
    changed = true
  }
  // 11-30 규칙 변경: 시즌 특별 예측의 '그 외 팀'(teamId 0)을 없앴다 → 남아 있는 예측은 참여 포인트를 돌려준다
  if (d.seasonPick?.status === 'pending' && d.seasonPick.teamId === 0) {
    addHistory(d, 'refund', '규칙 변경으로 환불 · 시즌 특별 예측 (그 외 팀)', d.seasonPick.stake)
    d.seasonPick = null
    changed = true
  }
  const pending = Object.values(d.picks).some((b) => b.status === 'pending' && !b.combo)
    || Object.values(d.combos ?? {}).some((c) => c.status === 'pending')
  const week = mondayKey(new Date())
  if (d.balance < REFILL_BELOW && !pending && d.refillWeek !== week && d.history.length) {
    addHistory(d, 'refill', '주간 기본 지급 (0P 회복)', WEEKLY_REFILL)
    d.refillWeek = week
    changed = true
  }
  if (changed) saveUser(nick, d)
  return d
}

function mondayKey(date) {
  const kst = new Date(date.getTime() + 9 * 3600000)
  const day = (kst.getUTCDay() + 6) % 7
  kst.setUTCDate(kst.getUTCDate() - day)
  return kst.toISOString().slice(0, 10)
}

/** 예측 순이익 = 맞혀서 받은 포인트 − 참여한 포인트 (정산된 예측만). 랭킹 기준 */
function profitOf(d) {
  const done = [...Object.values(d.picks).filter((b) => !b.combo), ...Object.values(d.combos ?? {}), ...(d.seasonPick ? [d.seasonPick] : [])]
    .filter((b) => b.status !== 'pending')
  return done.reduce((s, b) => s - b.stake + (b.status === 'won' ? payout(b.stake, b.multiplier) : 0), 0)
}

function publicMe(ctx) {
  const u = currentProfile(ctx)
  if (!u) return null
  const d = settle(ctx, u.nickname)
  // 목록에서 빠진 아이템(12-09 e-hex·t-over 등)을 장착하고 있었으면 장착 없음으로 본다
  const equipped = Object.fromEntries(Object.entries(d.equipped).map(([cat, id]) => [cat, ITEM_BY_ID[id] ?? null]))
  const settled = Object.values(d.picks).filter((b) => b.status !== 'pending')
  const won = settled.filter((b) => b.status === 'won')
  return {
    nickname: u.nickname, admin: u.admin, teamId: u.teamId ?? null, team: ctx.teamsById[u.teamId] ?? null,
    createdAt: u.createdAt, storage: 'browser', equipped,
    stats: { picks: Object.keys(d.picks).length, hits: won.length, settled: settled.length,
      bestMultiplier: won.reduce((m, b) => Math.max(m, b.multiplier), 0) || null, profit: profitOf(d) },
  }
}

// ── 예측 게임 공통 ──
function withMultiplier(m) {
  const p = m.prediction
  return { ...m, multiplier: p ? { home: multiplierOf(p.pHome), draw: multiplierOf(p.pDraw), away: multiplierOf(p.pAway) } : null }
}

// 시즌 특별 예측 선택지: 우승 확률 상위 7팀 (11-30 규칙 변경: '그 외 팀' 없음, 배수 최대 ×50 → 선택지가 7개로 고정)
const SEASON_TEAMS = 7
function seasonOptions(ctx) {
  if (!ctx.simulation?.items?.length) return []
  return [...ctx.simulation.items]
    .sort((a, b) => b.title - a.title)
    .slice(0, SEASON_TEAMS)
    .map((r) => ({ teamId: r.team.id, team: r.team, p: r.title, multiplier: seasonMultiplierOf(r.title) }))
}

// 모델 기준선: 26/27 끝난 경기마다 자기 예측(가장 높은 확률)에 MODEL_STAKE를 썼다고 계산한 순이익
const MODEL_STAKE = 50
function modelProfit(ctx) {
  return ctx.matches
    .filter((m) => isFinished(m) && m.prediction)
    .reduce((sum, m) => {
      const pick = topOutcome(m.prediction)
      return sum - MODEL_STAKE + (pick === outcome(m) ? payout(MODEL_STAKE, multiplierOf(probOf(m.prediction, pick))) : 0)
    }, 0)
}

function leaderboard(ctx) {
  const model = { name: `${MODEL_NAME} (기준선)`, profit: modelProfit(ctx), stake: MODEL_STAKE }
  const u = currentProfile(ctx)
  const me = u ? { name: u.nickname, profit: profitOf(settle(ctx, u.nickname)) } : null
  if (!ctx.sampleBoard) {
    // C1: 다른 사람 기록은 서버(C2)가 생겨야 볼 수 있다. 나와 모델만 비교한다
    return { scope: 'browser', participants: null, top: [], model: { ...model, rank: null }, me: me && { ...me, rank: null },
      aboveModel: null, meAboveModel: me ? me.profit > model.profit : null }
  }
  return ctx.sampleBoard(model, me)
}

// ── 라우터: 처리하는 주소면 응답, 아니면 null ──
export function gameRoutes(p, q, method, body, ctx) {
  const u = currentProfile(ctx)
  const need = () => fail(401, 'Unauthorized', 'profile required')
  const taken = (nick) => (ctx.reservedNames ?? []).includes(nick) || Boolean(profiles()[nick])
  const nickOk = (nick) => nick.length >= NICK_MIN && nick.length <= NICK_MAX && !/[<>"'`]/.test(nick)

  // 프로필 (C1: 비밀번호 없음, 이 브라우저에만 저장)
  if (p === '/api/profile' && method === 'GET') return u ? ok(publicMe(ctx)) : need()
  if (p === '/api/profile/list') {
    return ok({ items: Object.values(profiles()).map((x) => ({ nickname: x.nickname, createdAt: x.createdAt })) })
  }
  if (p === '/api/profile/nicknames/check') {
    const nick = String(q.get('nickname') ?? '').trim()
    return ok({ nickname: nick, available: nickOk(nick) && !taken(nick) })
  }
  if (p === '/api/profile' && method === 'POST') {
    const nickname = String(body?.nickname ?? '').trim()
    const ag = body?.agreements ?? {}
    if (!nickOk(nickname)) return fail(400, 'Bad Request', `nickname: ${NICK_MIN}-${NICK_MAX} chars`)
    if (!ag.age || !ag.terms) return fail(400, 'Bad Request', 'agreements: required items missing')
    if (taken(nickname)) return fail(409, 'Conflict', 'nickname: taken')
    const all = profiles()
    all[nickname] = { nickname, teamId: body?.teamId ? Number(body.teamId) : null, alerts: Boolean(ag.alerts), createdAt: nowIso() }
    store.set('profiles', all)
    const d = emptyData()
    addHistory(d, 'join', '시작 보상', SIGNUP_BONUS)
    saveUser(nickname, d)
    store.set('session', nickname)
    return ok(publicMe(ctx))
  }
  if (p === '/api/profile/switch' && method === 'POST') {
    const nickname = String(body?.nickname ?? '')
    if (!profiles()[nickname]) return fail(404, 'Not Found', 'profile not found')
    store.set('session', nickname)
    return ok(publicMe(ctx))
  }
  if (p === '/api/profile/demo' && method === 'POST') {
    if (!ctx.seedDemo) return fail(404, 'Not Found', 'demo is mock only')
    ctx.seedDemo(ctx, { store, profiles, saveUser, emptyData, ITEM_BY_ID })
    return ok(publicMe(ctx))
  }
  if (p === '/api/profile/logout' && method === 'POST') {
    store.set('session', null)
    return ok({})
  }

  // 지갑
  if (p === '/api/me/wallet') {
    if (!u) return need()
    const d = settle(ctx, u.nickname)
    const pending = [...Object.values(d.picks).filter((b) => b.status === 'pending' && !b.combo),
      ...Object.values(d.combos ?? {}).filter((c) => c.status === 'pending')]
    const seasonPending = d.seasonPick?.status === 'pending' ? d.seasonPick : null
    const all = [...pending, ...(seasonPending ? [seasonPending] : [])]
    return ok({
      balance: d.balance,
      inPlay: all.reduce((s, b) => s + b.stake, 0),
      potential: all.reduce((s, b) => s + payout(b.stake, b.multiplier), 0),
      profit: profitOf(d),
      checkedInToday: d.checkin === kstDay(nowIso()),
      history: d.history.slice(0, 50),
    })
  }
  if (p === '/api/me/check-in' && method === 'POST') {
    if (!u) return need()
    const d = settle(ctx, u.nickname)
    const today = kstDay(nowIso())
    if (d.checkin === today) return fail(409, 'Conflict', 'check-in: already today')
    d.checkin = today
    addHistory(d, 'checkin', '출석 보상', CHECKIN_BONUS)
    saveUser(u.nickname, d)
    return ok({ balance: d.balance })
  }

  // 알림 설정 (실제 알림 발송은 서버 작업)
  if (p === '/api/me/alerts') {
    if (!u) return need()
    if (method === 'PUT') {
      store.set(`alerts:${u.nickname}`, body)
      return ok(body)
    }
    return ok(store.get(`alerts:${u.nickname}`, { teamIds: u.teamId ? [u.teamId] : [], lineup: true, bigChange: true, result: false, gameDeadline: true }))
  }

  // 치장
  if (p === '/api/shop' && method === 'GET') {
    const d = u ? settle(ctx, u.nickname) : null
    return ok({
      balance: d?.balance ?? null,
      items: SHOP_ITEMS.map((i) => ({ ...i, owned: Boolean(d?.owned.includes(i.id)), equipped: d?.equipped[i.category] === i.id })),
    })
  }
  let m
  if ((m = p.match(/^\/api\/shop\/([\w-]+)\/purchase$/)) && method === 'POST') {
    if (!u) return need()
    const item = ITEM_BY_ID[m[1]]
    if (!item) return fail(404, 'Not Found', 'item not found')
    const d = settle(ctx, u.nickname)
    if (item.achievement) return fail(409, 'Conflict', 'item: achievement only')
    if (d.owned.includes(item.id)) return fail(409, 'Conflict', 'item: already owned')
    if (d.balance < item.price) return fail(409, 'Conflict', 'balance: insufficient')
    addHistory(d, 'shop', `치장 · ${itemLabel(item)} 구매`, -item.price)
    d.owned.push(item.id)
    d.equipped[item.category] = item.id
    saveUser(u.nickname, d)
    return ok({ balance: d.balance, owned: d.owned, equipped: d.equipped })
  }
  if (p === '/api/me/equipped' && method === 'PUT') {
    if (!u) return need()
    const d = settle(ctx, u.nickname)
    const { category, itemId } = body ?? {}
    if (!SHOP_CATEGORIES.includes(category)) return fail(400, 'Bad Request', 'category: invalid')
    if (itemId && (!d.owned.includes(itemId) || ITEM_BY_ID[itemId]?.category !== category)) return fail(409, 'Conflict', 'item: not owned')
    if (itemId) d.equipped[category] = itemId
    else delete d.equipped[category]
    saveUser(u.nickname, d)
    return ok({ equipped: d.equipped })
  }

  // 예측 게임
  if (p === '/api/game' && method === 'GET') {
    const d = u ? settle(ctx, u.nickname) : null
    const round = ctx.gameRound()
    return ok({
      participants: ctx.sampleBoard ? ctx.participants : null,
      round: { matchday: round.matchday, matches: round.matches.map(withMultiplier) },
      myPicks: d ? Object.fromEntries(Object.entries(d.picks).filter(([, b]) => b.status === 'pending')) : {},
      seasonPick: d?.seasonPick ?? null,
      seasonOptions: seasonOptions(ctx),
      seasonDeadline: '2027-01-31T23:59:00Z',
      balance: d?.balance ?? null,
      // 시즌 예측도 예측당 참여 포인트와 같은 범위 (12-09). seasonStakeStep이 있으면 프론트가 범위로 검사한다
      rules: { defaultStake: DEFAULT_STAKE, minStake: MIN_MATCH_STAKE, stakeStep: MATCH_STAKE_STEP, maxStake: MAX_MATCH_STAKE,
        seasonMinStake: MIN_MATCH_STAKE, seasonStakeStep: MATCH_STAKE_STEP, seasonMaxStake: MAX_MATCH_STAKE, seasonMaxMultiplier: SEASON_MAX_MULTIPLIER },
      leaderboard: leaderboard(ctx),
    })
  }
  if (p === '/api/game/picks' && method === 'PUT') {
    if (!u) return need()
    const d = settle(ctx, u.nickname)
    const open = new Map(ctx.gameRound().matches.filter((x) => isOpen(x) && new Date(x.kickoffAt) > new Date()).map((x) => [String(x.id), x]))
    const wanted = Object.entries(body?.picks ?? {})
    for (const [id, b] of wanted) {
      if (!open.has(id)) return fail(409, 'Conflict', `match ${id}: closed`)
      if (!['HOME', 'DRAW', 'AWAY'].includes(b?.choice)) return fail(400, 'Bad Request', 'choice must be HOME, DRAW or AWAY')
      if (!isMatchStake(Number(b?.stake))) return fail(400, 'Bad Request', `stake must be a multiple of ${MATCH_STAKE_STEP} between ${MIN_MATCH_STAKE} and ${MAX_MATCH_STAKE}`)
      if (!open.get(id).prediction) return fail(409, 'Conflict', `match ${id}: no prediction`)
    }
    // 조합 (12-19, 서버 PickService와 같은 규칙): 새 경기 2개 이상, 같은 참여 포인트, 참여 포인트는 한 번
    const changedNow = wanted.filter(([id, b]) => !(d.picks[id]?.choice === b.choice && d.picks[id]?.stake === Number(b.stake)))
    for (const [id] of changedNow) {
      if (d.picks[id]?.combo) return fail(409, 'Conflict', `match ${id}: in combo`)
    }
    if (body?.combo === true && wanted.length >= 2) {
      if (new Set(wanted.map(([, b]) => Number(b.stake))).size > 1) return fail(400, 'Bad Request', 'combo: every pick needs the same stake')
      if (changedNow.length === 0) { saveUser(u.nickname, d); return ok({ balance: d.balance, picks: d.picks }) }
      if (changedNow.length !== wanted.length || changedNow.some(([id]) => d.picks[id])) return fail(409, 'Conflict', 'combo: only new picks')
      const stake = Number(wanted[0][1].stake)
      if (stake > d.balance) return fail(409, 'Conflict', 'balance: insufficient')
      const legs = wanted.map(([id, b]) => [id, b, multiplierOf(probOf(open.get(id).prediction, b.choice))])
      const multiplier = comboMultiplierOf(legs.map(([, , m]) => m))
      const cid = String(Date.now())
      d.combos = { ...(d.combos ?? {}), [cid]: { stake, multiplier, status: 'pending', at: nowIso() } }
      addHistory(d, 'pick', `조합 예측 · ${label(open.get(legs[0][0]))} 외 ${legs.length - 1}경기 (×${multiplier.toFixed(2)})`, -stake)
      for (const [id, b, m] of legs) {
        d.picks[id] = { choice: b.choice, stake, multiplier: m, status: 'pending', at: nowIso(), combo: Number(cid), comboMultiplier: multiplier, comboStatus: 'pending' }
      }
      saveUser(u.nickname, d)
      return ok({ balance: d.balance, picks: d.picks })
    }
    // 바뀐 예측만: 예전 참여 포인트를 돌려주고 새로 참여한다 (보상 배수는 이 시점 값으로 고정)
    const refund = wanted.reduce((s, [id]) => s + (d.picks[id]?.status === 'pending' ? d.picks[id].stake : 0), 0)
    const cost = wanted.reduce((s, [, b]) => s + Number(b.stake), 0)
    if (cost - refund > d.balance) return fail(409, 'Conflict', 'balance: insufficient')
    for (const [id, b] of wanted) {
      const x = open.get(id)
      const prev = d.picks[id]
      if (prev?.status === 'pending' && prev.choice === b.choice && prev.stake === Number(b.stake)) continue
      if (prev?.status === 'pending') addHistory(d, 'refund', `예측 변경 · ${label(x)} 참여 포인트 반환`, prev.stake)
      addHistory(d, 'pick', `예측 · ${label(x)}`, -Number(b.stake))
      d.picks[id] = { choice: b.choice, stake: Number(b.stake), multiplier: multiplierOf(probOf(x.prediction, b.choice)), status: 'pending', at: nowIso() }
    }
    saveUser(u.nickname, d)
    return ok({ balance: d.balance, picks: d.picks })
  }
  if (p === '/api/game/season-pick' && method === 'PUT') {
    if (!u) return need()
    const d = settle(ctx, u.nickname)
    const opt = seasonOptions(ctx).find((o) => o.teamId === Number(body?.teamId))
    const stake = Number(body?.stake)
    if (!opt) return fail(400, 'Bad Request', 'teamId: invalid')
    if (!isMatchStake(stake)) return fail(400, 'Bad Request', `stake must be a multiple of ${MATCH_STAKE_STEP} between ${MIN_MATCH_STAKE} and ${MAX_MATCH_STAKE}`)
    const refund = d.seasonPick?.status === 'pending' ? d.seasonPick.stake : 0
    if (stake - refund > d.balance) return fail(409, 'Conflict', 'balance: insufficient')
    const name = opt.team?.nameKo ?? opt.label
    if (refund) addHistory(d, 'refund', '시즌 특별 예측 변경 · 참여 포인트 반환', refund)
    addHistory(d, 'pick', `시즌 특별 예측 · ${name} 우승`, -stake)
    d.seasonPick = { teamId: opt.teamId, name, stake, multiplier: opt.multiplier, status: 'pending', at: nowIso() }
    saveUser(u.nickname, d)
    return ok({ balance: d.balance, seasonPick: d.seasonPick })
  }
  if (p === '/api/game/leaderboard') return ok(leaderboard(ctx))
  if (p === '/api/game/me') {
    if (!u) return need()
    const d = settle(ctx, u.nickname)
    const rows = Object.entries(d.picks)
      .map(([id, b]) => {
        const x = ctx.matches.find((mm) => mm.id === Number(id))
        return x && { match: x, ...b, payout: payout(b.stake, b.combo ? b.comboMultiplier : b.multiplier) }
      })
      .filter(Boolean)
      .sort((a, b) => b.match.kickoffAt.localeCompare(a.match.kickoffAt))
    const lb = leaderboard(ctx)
    return ok({ user: { nickname: u.nickname }, balance: d.balance, profit: profitOf(d), rank: lb.me?.rank ?? null,
      participants: lb.participants, modelProfit: lb.model.profit, picks: rows, seasonPick: d.seasonPick })
  }
  return null
}

export { addHistory, MODEL_STAKE }
