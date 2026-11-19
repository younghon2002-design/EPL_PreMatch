// 백엔드 API 목록 (PLAN 11절, conventions.md). 화면은 이 함수들만 쓴다
import { request } from './client.js'

const qs = (params) => {
  const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''))
  return s.toString() ? `?${s}` : ''
}

export const api = {
  /** 경기 목록 {items}. 인자: from·to(KST 날짜 YYYY-MM-DD), team, matchday */
  matches: (params = {}, signal) => request(`/api/matches${qs(params)}`, { signal }),
  /** 경기 상세 {match, scorers, comparison, headToHead, unavailable, stats, modelScore, vote, result} */
  match: (id, signal) => request(`/api/matches/${id}`, { signal }),
  /** 투표: choice는 HOME · DRAW · AWAY. 마감이면 409 */
  vote: (id, choice) => request(`/api/matches/${id}/vote`, { method: 'POST', body: { choice } }),
  standings: (signal) => request('/api/standings', { signal }),
  teams: (signal) => request('/api/teams', { signal }),
  team: (id, signal) => request(`/api/teams/${id}`, { signal }),
  player: (id, signal) => request(`/api/players/${id}`, { signal }),
  /** 뉴스 {items, page, size, hasNext}. page는 0부터 */
  news: (params = {}, signal) => request(`/api/news${qs(params)}`, { signal }),
  accuracy: (signal) => request('/api/predictions/accuracy', { signal }),
  freshness: (signal) => request('/api/meta/freshness', { signal }),
}
