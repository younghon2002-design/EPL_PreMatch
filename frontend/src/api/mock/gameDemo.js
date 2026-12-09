// mock 모드 전용: 예측 게임 샘플 랭킹 · 참여자 수 · 체험 계정 (실제 모드에는 넣지 않는다, client.js 참고)
// 랭킹 기준은 '예측 순이익' (맞혀서 받은 포인트 − 참여한 포인트). 다른 참여자는 시안처럼 [ ] 자리 표시
import { seeded } from './samples.js'
import { isFinished, outcome } from '../../lib/rounds.js'
import { probOf, topOutcome } from '../../lib/prob.js'
import { CHECKIN_BONUS, SIGNUP_BONUS, multiplierOf, payout } from '../../lib/points.js'
import { addHistory } from '../local/game.js'
import { itemLabel } from '../../lib/cosmetics.js'

export const PARTICIPANTS = 1203
const SAMPLE_NAMES = Array.from({ length: 50 }, (_, i) => `[닉네임 ${i + 1}]`)

const SAMPLES = (() => {
  const rnd = seeded(20261120)
  let profit = 2400
  return SAMPLE_NAMES.map((name, i) => {
    const row = { name, profit }
    profit -= Math.round(i < 10 ? 30 + rnd() * 120 : 10 + rnd() * 30)
    return row
  })
})()

// 샘플 분포에서의 순위: 상위 50명은 표 그대로, 그 아래는 순이익 0 근처에 참여자 절반이 있다고 가정
function rankOf(profit) {
  if (profit >= SAMPLES[49].profit) return SAMPLES.filter((o) => o.profit > profit).length + 1
  return Math.min(PARTICIPANTS, Math.max(51, Math.round(PARTICIPANTS * (0.5 - profit / 5000))))
}

function sampleBoard(model, me) {
  const modelRank = rankOf(model.profit)
  return {
    scope: 'sample',
    participants: PARTICIPANTS,
    top: SAMPLES.slice(0, 50).map((r, i) => ({ rank: i + 1, ...r })),
    model: { ...model, rank: modelRank },
    me: me && { ...me, rank: rankOf(me.profit) },
    aboveModel: modelRank - 1,
    meAboveModel: me ? me.profit > model.profit : null,
  }
}

// 체험 계정: 시안과 같은 상태로 채운다 (발표·확인용)
function seedDemo(ctx, { store, profiles, saveUser, emptyData, ITEM_BY_ID }) {
  const nickname = '체험 계정'
  const all = profiles()
  all[nickname] = { nickname, teamId: 57, alerts: true, createdAt: '2026-10-02T03:00:00Z' }
  store.set('profiles', all)
  const d = emptyData()
  addHistory(d, 'join', '시작 보상', SIGNUP_BONUS, '2026-10-02T03:00:00Z')
  // 끝난 경기 몇 개에 참여한 기록 (모델 확률로 만든 실제 보상 배수)
  const done = ctx.matches.filter((m) => isFinished(m) && m.prediction).slice(-40)
  const rnd = seeded(77)
  done.forEach((m, i) => {
    if (i % 4) return
    const choice = rnd() < 0.6 ? topOutcome(m.prediction) : ['HOME', 'DRAW', 'AWAY'][Math.floor(rnd() * 3)]
    const stake = i % 8 ? 50 : 100
    const multiplier = multiplierOf(probOf(m.prediction, choice))
    const label = `${m.home.nameKo} vs ${m.away.nameKo}`
    addHistory(d, 'pick', `예측 · ${label}`, -stake, m.kickoffAt)
    const won = outcome(m) === choice
    addHistory(d, won ? 'win' : 'miss', won ? `적중 · ${label} (${stake}P × ${multiplier.toFixed(2)})` : `빗나감 · ${label} (참여 ${stake}P)`,
      won ? payout(stake, multiplier) : 0, m.kickoffAt.replace('T15', 'T18'))
    d.picks[m.id] = { choice, stake, multiplier, status: won ? 'won' : 'lost', at: m.kickoffAt }
  })
  for (const day of ['2026-11-17', '2026-11-18', '2026-11-19']) addHistory(d, 'checkin', '출석 보상', CHECKIN_BONUS, `${day}T00:30:00Z`)
  for (const id of ['e-shield', 'f-silver']) {
    const item = ITEM_BY_ID[id]
    if (d.balance >= item.price) {
      addHistory(d, 'shop', `치장 · ${itemLabel(item)} 구매`, -item.price, '2026-11-19T10:00:00Z')
      d.owned.push(id)
      d.equipped[item.category] = id
    }
  }
  saveUser(nickname, d)
  store.set('session', nickname)
}

/** local/index.js configureLocal()에 넘기는 mock 전용 값 */
export const mockGameExtras = {
  mock: true,
  participants: PARTICIPANTS,
  reservedNames: SAMPLE_NAMES,
  sampleBoard,
  seedDemo,
}
