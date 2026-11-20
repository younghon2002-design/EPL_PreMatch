// 백엔드 API 목록. 화면은 이 함수들만 쓴다
// - 기존: PLAN 11절 · docs/api/conventions.md
// - [제안]: 시안 화면을 위해 새로 필요한 API. 모양은 frontend/API_PROPOSAL.md, 지금은 mock에만 있다
import { request } from './client.js'

const qs = (params) => {
  const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''))
  return s.toString() ? `?${s}` : ''
}

export const api = {
  /** 경기 목록 {items}. 인자: team, matchday */
  matches: (params = {}, signal) => request(`/api/matches${qs(params)}`, { signal }),
  /** 경기 상세 {match, ..., vote, result, predictionHistory[제안]} */
  match: (id, signal) => request(`/api/matches/${id}`, { signal }),
  /** 팬 투표: choice는 HOME · DRAW · AWAY. 마감이면 409 */
  vote: (id, choice) => request(`/api/matches/${id}/vote`, { method: 'POST', body: { choice } }),
  standings: (signal) => request('/api/standings', { signal }),
  teams: (signal) => request('/api/teams', { signal }),
  team: (id, signal) => request(`/api/teams/${id}`, { signal }),
  /** 뉴스 {items, page, size, hasNext}. 인자: team, sort(latest·relevance), page(0부터) */
  news: (params = {}, signal) => request(`/api/news${qs(params)}`, { signal }),
  accuracy: (signal) => request('/api/predictions/accuracy', { signal }),
  freshness: (signal) => request('/api/meta/freshness', { signal }),

  // ── [제안] 시안 화면용 ──
  /** 팀 레이팅 {asOf, items[{team, att, dfn, elo, *Rank, trend}], model} */
  ratings: (signal) => request('/api/ratings', { signal }),
  /** 시즌 시뮬레이션 {afterRound, simulations, remaining, items, titleTrend, keyMatch} */
  simulation: (signal) => request('/api/simulation', { signal }),
  /** 모델 성적 {matchCount, accuracy, logLoss, bootstrap, cumulative, calibration, walkForward, rounds} */
  performance: (signal) => request('/api/predictions/performance', { signal }),
  player: (id, signal) => request(`/api/players/${id}`, { signal }),

  // 회원
  me: (signal) => request('/api/auth/me', { signal }),
  signup: (body) => request('/api/auth/signup', { method: 'POST', body }),
  login: (body) => request('/api/auth/login', { method: 'POST', body }),
  demoLogin: () => request('/api/auth/demo', { method: 'POST' }), // mock 전용 체험 계정
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  nicknameAvailable: (nickname) => request(`/api/auth/nicknames/check${qs({ nickname })}`, { method: 'GET', fresh: true }),

  // 보유 포인트(지갑): {balance, staked, potential, seasonProfit, checkedInToday, history[]}
  wallet: (signal) => request('/api/me/wallet', { signal }),
  checkIn: () => request('/api/me/check-in', { method: 'POST' }),

  // 꾸미기 상점: {balance, items[{id, category, name, price, color, shape, tag, achievement, owned, equipped}]}
  shop: (signal) => request('/api/shop', { signal }),
  purchase: (itemId) => request(`/api/shop/${itemId}/purchase`, { method: 'POST' }),
  equip: (category, itemId) => request('/api/me/equipped', { method: 'PUT', body: { category, itemId } }),

  // 예측 게임 (포인트 걸기): {round{matches(+odds)}, myBets, seasonOptions(+odds), seasonBet, balance, rules, leaderboard}
  game: (signal) => request('/api/game', { signal }),
  saveBets: (bets) => request('/api/game/bets', { method: 'PUT', body: { bets } }),
  saveSeasonBet: (teamId, stake) => request('/api/game/season-bet', { method: 'PUT', body: { teamId, stake } }),
  leaderboard: (signal) => request('/api/game/leaderboard', { signal }),
  myGame: (signal) => request('/api/game/me', { signal }),

  alerts: (signal) => request('/api/me/alerts', { signal }),
  saveAlerts: (body) => request('/api/me/alerts', { method: 'PUT', body }),

  adminOverview: (signal) => request('/api/admin/overview', { signal }),
  addAbsence: (body) => request('/api/admin/absences', { method: 'POST', body }),
}
