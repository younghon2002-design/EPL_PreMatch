// 메뉴 구성. stage-4 '확정 전에 정할 것 1'이 정해지면 이 배열만 고치면 된다 (임시안: 리그 · 팀 · 뉴스 · 모델)

export const MAIN_MENU = [
  {
    key: 'league',
    label: '리그',
    to: '/',
    // 이 주소들에 있으면 '리그'가 켜진다
    paths: ['/', '/standings', '/matches'],
    hero: { title: 'Premier League', kicker: '2026/27 시즌', titleFont: 'league' },
    tabs: [
      { label: '홈', to: '/' },
      { label: '순위', to: '/standings' },
    ],
  },
  {
    key: 'teams',
    label: '팀',
    to: '/teams',
    paths: ['/teams', '/players'],
    hero: { title: '팀', kicker: '20개 구단' },
    tabs: [],
  },
  {
    key: 'news',
    label: '뉴스',
    to: '/news',
    paths: ['/news'],
    hero: { title: '뉴스', kicker: 'BBC · Sky Sports · The Athletic' },
    tabs: [],
  },
  {
    key: 'model',
    label: '모델',
    to: '/model',
    paths: ['/model'],
    hero: { title: '모델', kicker: 'AI 승무패 확률' },
    tabs: [],
  },
]

/** 지금 주소가 속한 상단 메뉴 */
export function menuForPath(pathname) {
  const hit = (path) => (path === '/' ? pathname === '/' : pathname === path || pathname.startsWith(path + '/'))
  return MAIN_MENU.find((m) => m.paths.some(hit)) ?? null
}
