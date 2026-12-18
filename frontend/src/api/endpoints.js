// 백엔드 API 목록. 화면은 이 함수들만 쓴다
// - 기존: PLAN 11절 · docs/api/conventions.md
// - [제안]: 시안 화면을 위해 새로 필요한 API. 모양은 frontend/API_PROPOSAL.md, 지금은 mock에만 있다
import { request } from './client.js'

const qs = (params) => {
  const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''))
  return s.toString() ? `?${s}` : ''
}

/** /api/news 한 번에 받을 수 있는 최대 기사 수 (백엔드 7-1) */
export const NEWS_MAX_SIZE = 50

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
  /** 팀 시즌 기록 {team, asOf, record, metrics{항목: {value, perMatch, leagueAvg, rank, lowerIsBetter, matches}}, home, away, recent, rating} (12-10, conventions '팀 시즌 기록') */
  teamSeasonStats: (id, signal) => request(`/api/teams/${id}/season-stats`, { signal }),
  /** 뉴스 {items, page, size, hasNext}. 인자: team, page(0부터), size(최대 NEWS_MAX_SIZE, 넘으면 서버 400)
   *  sort=views(조회순)와 기사 imageUrl·views는 영훈에게 요청한 것 (11-26). 생기기 전에는 프론트가 쓰지 않는다 */
  news: (params = {}, signal) =>
    request(`/api/news${qs({ ...params, size: params.size && Math.min(params.size, NEWS_MAX_SIZE) })}`, { signal }),
  /** 기사 클릭 수 +1 (조회순용, 요청 중인 API). VITE_NEWS_V2=on일 때만 부른다 (mock은 늘) */
  newsClick: (id) => request(`/api/news/${encodeURIComponent(id)}/click`, { method: 'POST' }),
  /** 라인업 {home, away}: 팀마다 {team, kind(predicted·official·actual), formation, method, hitCount, available, players} 또는 null */
  lineups: (id, signal) => request(`/api/matches/${id}/lineups`, { signal }),
  /** 라인업 선수 서랍 {player, thisMatch, recent} (그 경기 기록 + 그 경기 전 최근 5경기) */
  matchPlayer: (id, playerId, signal) => request(`/api/matches/${id}/players/${playerId}`, { signal }),
  /** 선수 페이지 {player, seasonStats, upcoming, matchLog(오름차순)} */
  player: (id, signal) => request(`/api/players/${id}`, { signal }),
  /** 선수 순위 {items: [{rank, id, webName, nameKo, position, team, goals, assists, points, minutes, photoUrl}]}. sort = goals·assists·points(골+도움) */
  playerRanking: (params = {}, signal) => request(`/api/players${qs(params)}`, { signal }),
  /** 선수 검색 {items: [{id, webName, nameKo, position, team, photoUrl}]} 최대 8명. q는 1~50자 (12-09, conventions '선수 검색') */
  searchPlayers: (q, signal) => request(`/api/players/search${qs({ q })}`, { signal }),
  /** 베스트 11 (FPL 라운드 점수): {season, basis, rounds, latest} · 라운드 하나 · 시즌 선정 횟수 순위 (12-05) */
  bestXi: (signal) => request('/api/best-xi', { signal }),
  bestXiRound: (round, signal) => request(`/api/best-xi/rounds/${round}`, { signal }),
  bestXiSelections: (params = {}, signal) => request(`/api/best-xi/selections${qs(params)}`, { signal }),
  accuracy: (signal) => request('/api/predictions/accuracy', { signal }),
  freshness: (signal) => request('/api/meta/freshness', { signal }),

  // ── [제안] 시안 화면용 ──
  /** 팀 레이팅 {asOf, items[{team, att, dfn, elo, *Rank, trend}], model} */
  ratings: (signal) => request('/api/ratings', { signal }),
  /** 시즌 시뮬레이션 {afterRound, simulations, remaining, items, titleTrend, keyMatch} */
  simulation: (signal) => request('/api/simulation', { signal }),
  /** 모델 성적 {matchCount, accuracy, logLoss, bootstrap, cumulative, calibration, walkForward, rounds} */
  performance: (signal) => request('/api/predictions/performance', { signal }),

  // ── 프로필 · 포인트 · 예측 게임 · 치장 (C1: src/api/local이 브라우저에서 처리, C2: 서버) ──
  // 프로필 me = {nickname, admin, teamId, team, createdAt, storage, equipped, stats{picks, hits, settled, bestMultiplier, profit}}
  me: (signal) => request('/api/profile', { signal }),
  createProfile: (body) => request('/api/profile', { method: 'POST', body }),
  /** 이 브라우저에 저장된 프로필 목록 (C1 전용. C2에서는 복구 코드로 불러오기) */
  profiles: (signal) => request('/api/profile/list', { signal, fresh: true }),
  switchProfile: (nickname) => request('/api/profile/switch', { method: 'POST', body: { nickname } }),
  demoLogin: () => request('/api/profile/demo', { method: 'POST' }), // mock 전용 체험 계정
  logout: () => request('/api/profile/logout', { method: 'POST' }),
  /** C2: 복구 코드로 프로필 불러오기 → me. 400 형식, 404 profile not found, 429 */
  restoreProfile: (recoveryCode) => request('/api/profile/restore', { method: 'POST', body: { recoveryCode } }),
  /** C2: 복구 코드 새로 받기 → {recoveryCode}. 예전 코드·다른 기기 로그인이 끊긴다. 429(IP당 분당 10번) */
  newRecoveryCode: () => request('/api/profile/recovery-code', { method: 'POST' }),
  /** C2: 프로필과 포인트·예측·치장 기록을 모두 지운다 → {}. 쿠키도 지운다. 403(Origin), 401(세션 없음) */
  deleteProfile: () => request('/api/profile', { method: 'DELETE' }),
  nicknameAvailable: (nickname) => request(`/api/profile/nicknames/check${qs({ nickname })}`, { fresh: true }),

  // 보유 포인트: {balance, inPlay, potential, profit, checkedInToday, history[{at, type, text, delta, balance}]}
  wallet: (signal) => request('/api/me/wallet', { signal }),
  checkIn: () => request('/api/me/check-in', { method: 'POST' }),

  // 치장: {balance, items[{id, category, name, price, color, shape, tag, achievement, owned, equipped}]}
  shop: (signal) => request('/api/shop', { signal }),
  purchase: (itemId) => request(`/api/shop/${itemId}/purchase`, { method: 'POST' }),
  equip: (category, itemId) => request('/api/me/equipped', { method: 'PUT', body: { category, itemId } }),

  // 예측 게임: {round{matches(+multiplier)}, myPicks, seasonOptions(+multiplier), seasonPick, balance, rules, leaderboard}
  game: (signal) => request('/api/game', { signal }),
  // combo: 새 경기 2개 이상을 하나의 조합으로 (배수를 곱하고 모두 맞혀야 받는다, 12-19)
  savePicks: (picks, combo = false) => request('/api/game/picks', { method: 'PUT', body: combo ? { picks, combo: true } : { picks } }),
  saveSeasonPick: (teamId, stake) => request('/api/game/season-pick', { method: 'PUT', body: { teamId, stake } }),
  /** 랭킹 = 예측 순이익 순 {scope(sample·browser·server), participants, top[{rank, name, profit}], model, me, aboveModel} */
  leaderboard: (signal) => request('/api/game/leaderboard', { signal }),
  myGame: (signal) => request('/api/game/me', { signal }),

  alerts: (signal) => request('/api/me/alerts', { signal }),
  saveAlerts: (body) => request('/api/me/alerts', { method: 'PUT', body }),

  adminOverview: (signal) => request('/api/admin/overview', { signal }),
  addAbsence: (body) => request('/api/admin/absences', { method: 'POST', body }),
}
