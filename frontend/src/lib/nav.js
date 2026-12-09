// 메뉴 구성 (시안: 리그 · 팀 · 예측 게임 · 모델 + 시작하기/마이). 상단 메뉴 갈래마다 섹션 헤더와 하위 탭을 둔다

export const MAIN_MENU = [
  {
    key: 'league',
    label: '리그',
    short: '리그',
    icon: 'trophy',
    to: '/',
    // 이 주소들에 있으면 '리그'가 켜진다
    paths: ['/', '/best-xi', '/news', '/results', '/standings', '/simulation', '/matches'],
    hero: { title: 'Premier League', kicker: 'season', titleFont: 'league', logo: true }, // 알림 받기 버튼은 발송이 생길 때까지 숨김
    tabs: [
      { label: '일정 · 결과', to: '/' },   // 홈 = 주요 매치 + 시즌 일정·결과 (일정 탭 11-29, 결과 탭 12-09에 합침)
      { label: '베스트 11', to: '/best-xi' },   // 12-09 팀 탭에서 옮김 (주소 그대로)
      { label: '뉴스', to: '/news' },
      { label: '순위', to: '/standings' },
      { label: '시즌 예측', to: '/simulation' },
    ],
  },
  {
    key: 'teams',
    label: '팀',
    short: '팀',
    icon: 'shield',
    to: '/teams',
    paths: ['/teams', '/matchup', '/players'],
    hero: { title: '팀', kicker: '20개 구단 · 상대 수준을 보정한 공격력·수비력과 Elo' },
    tabs: [
      { label: '팀 레이팅', to: '/teams' },
      { label: '가상 매치업', to: '/matchup' },
      { label: '선수 순위', to: '/players' },   // 12-09 시안
    ],
  },
  {
    key: 'game',
    label: '예측 게임',
    short: '게임',
    icon: 'target',
    to: '/game',
    paths: ['/game', '/shop'],
    hero: { title: '예측 게임', kicker: 'game' },
    tabs: [
      { label: '예측 참여', to: '/game' },   // 이번 라운드 + 시즌 특별 예측 (11-30)
      { label: '랭킹', to: '/game/ranking' },
      { label: '규칙', to: '/game/rules' },
      { label: '치장', to: '/shop' },
      { label: '내 기록', to: '/game/me' },
    ],
  },
  {
    key: 'model',
    label: '모델',
    short: '모델',
    icon: 'chart',
    to: '/model',
    paths: ['/model', '/legal'],
    hero: { title: 'PLUS xG', kicker: 'EPLPLUS 예측 모델 · xG + Elo 포아송 · 2024/25 시즌 검증' },   // 모델 이름 (lib/model.js)
    tabs: [
      { label: '성적', to: '/model' },
      { label: '작동 원리', to: '/model/about' },
      { label: '데이터·고지', to: '/legal' },
    ],
  },
]

// 모바일 하단 탭 (시안: 리그 · 팀 · 게임 · 모델 · 마이)
export const BOTTOM_MENU = [
  ...MAIN_MENU.map(({ key, short, icon, to }) => ({ key, label: short, icon, to })),
  { key: 'me', label: '마이', icon: 'user', to: '/me' },
]
export const ME_PATHS = ['/me', '/login', '/signup', '/alerts']

/** 지금 주소가 속한 상단 메뉴 */
export function menuForPath(pathname) {
  const hit = (path) => (path === '/' ? pathname === '/' : pathname === path || pathname.startsWith(path + '/'))
  return MAIN_MENU.find((m) => m.paths.some(hit)) ?? null
}
