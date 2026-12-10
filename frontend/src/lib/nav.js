// 메뉴 구성 (12-10 메뉴 개편 A안: 리그 · 팀·선수 · AI 예측 · 예측 게임 + 시작하기/마이). 상단 메뉴 갈래마다 섹션 헤더와 하위 탭을 둔다.
// 고지·정책(/legal)은 하단 고지 링크로만 가고, 섹션 헤더 없이 자기 제목을 쓴다

export const MAIN_MENU = [
  {
    key: 'league',
    label: '리그',
    short: '리그',
    icon: 'trophy',
    to: '/',
    // 이 주소들에 있으면 '리그'가 켜진다
    paths: ['/', '/best-xi', '/news', '/results', '/standings', '/matches'],
    hero: { title: '리그', kicker: '2026/27 프리미어리그 · 경기 일정과 결과, 순위, 라운드 베스트 11, 뉴스' },
    tabs: [
      { label: '일정 · 결과', to: '/' },   // 홈 = 주요 매치 + 시즌 일정·결과
      { label: '순위', to: '/standings' },
      { label: '베스트 11', to: '/best-xi' },
      { label: '뉴스', to: '/news' },
    ],
  },
  {
    key: 'teams',
    label: '팀·선수',
    short: '팀·선수',
    icon: 'shield',
    to: '/teams',
    paths: ['/teams', '/players'],
    hero: { title: '팀·선수', kicker: '20개 구단과 선수 · 팀을 고르면 시즌 기록, 스쿼드, 부상, 키플레이어' },
    tabs: [
      { label: '팀', to: '/teams' },
      { label: '선수 순위', to: '/players' },
    ],
  },
  {
    key: 'ai',
    label: 'AI 예측',
    short: 'AI 예측',
    icon: 'chart',
    to: '/simulation',
    paths: ['/simulation', '/matchup', '/model'],
    hero: { title: 'AI 예측', kicker: 'PLUS xG 모델 · 시즌 최종 순위 예측, 아무 두 팀 대결, 모델 성적과 원리' },
    tabs: [
      { label: '시즌 예측', to: '/simulation' },
      { label: '가상 매치업', to: '/matchup' },
      { label: '모델', to: '/model' },   // 성적 + 작동 원리를 한 화면으로 (12-10, 작동 원리는 /model?view=how)
    ],
  },
  {
    key: 'game',
    label: '예측 게임',
    short: '게임',
    icon: 'target',
    to: '/game',
    paths: ['/game', '/shop'],
    hero: { title: '예측 게임', kicker: 'game' },   // 가상 포인트로 승무패 맞히기 · 참여자 수
    tabs: [
      { label: '예측 참여', to: '/game' },   // 이번 라운드 + 시즌 특별 예측
      { label: '랭킹', to: '/game/ranking' },
      { label: '규칙', to: '/game/rules' },
      { label: '치장', to: '/shop' },
      // '내 기록'(/game/me)은 탭에서 뺐다. 마이페이지(헤더 프로필 메뉴)와 '내 예측'의 '전체 기록'에서 간다 (12-10 시안)
    ],
  },
]

// 모바일 하단 탭 (시안: 리그 · 팀·선수 · AI 예측 · 게임 · 마이)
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
