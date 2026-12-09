// 팀 색 (베스트 11 피치의 사진 테두리, 12-09 시안). 팀 색은 이 파일 한곳에만 둔다
// 키는 football-data TLA (운영 팀 목록 data/prod-check/fd-teams-0120.json 20팀과 대조, 12-09).
// 흰색이 주 색인 팀(풀럼·리즈·뉴캐슬·토트넘)은 사진(밝은 회색) 위에서 보이게 두 번째 색을 쓴다

export const TEAM_COLORS = {
  ARS: '#ef0107', // 아스널 · 빨강
  AVL: '#670e36', // 애스턴 빌라 · 클라레
  BHA: '#0057b8', // 브라이턴 · 파랑
  BOU: '#da291c', // 본머스 · 빨강
  BRE: '#e30613', // 브렌트퍼드 · 빨강
  CHE: '#034694', // 첼시 · 로열 블루
  COV: '#59cbe8', // 코번트리 · 하늘색
  CRY: '#1b458f', // 크리스털 팰리스 · 파랑
  EVE: '#003399', // 에버턴 · 파랑
  FUL: '#1a1a1a', // 풀럼 · 검정 (주 색 흰색)
  HUL: '#f5a12d', // 헐 시티 · 호박색
  IPS: '#3a64a3', // 입스위치 · 파랑
  LEE: '#1d428a', // 리즈 · 파랑 (주 색 흰색)
  LIV: '#c8102e', // 리버풀 · 빨강
  MCI: '#6cabdd', // 맨시티 · 하늘색
  MUN: '#da291c', // 맨유 · 빨강
  NEW: '#241f20', // 뉴캐슬 · 검정
  NOT: '#dd0000', // 노팅엄 · 빨강
  SUN: '#eb172b', // 선덜랜드 · 빨강
  TOT: '#132257', // 토트넘 · 남색 (주 색 흰색)
}

/** 골키퍼 테두리 (팀과 상관없이) */
export const GK_COLOR = '#ff8a00'

/** 목록에 없는 팀 */
export const DEFAULT_TEAM_COLOR = '#8e98a7'

/** 사진 테두리 색: 골키퍼는 주황, 아니면 팀 색 */
export const ringColor = (team, isKeeper = false) => (isKeeper ? GK_COLOR : TEAM_COLORS[team?.tla] ?? DEFAULT_TEAM_COLOR)
