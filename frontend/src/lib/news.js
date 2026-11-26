// 뉴스 화면에서 같이 쓰는 계산 (주요 뉴스 · 응원 팀 뉴스 · 추천 · 검색 · 클릭 수)
import { api } from '../api/endpoints.js'
import { IS_MOCK } from '../api/client.js'
import { store } from '../api/local/store.js'
import { externalHref, plainText } from './safe.js'
import { kstDateKey } from './time.js'
import { shortName } from './teams.js'

export const NEWS_SOURCE = { bbc: 'BBC Sport', sky: 'Sky Sports', athletic: 'The Athletic' }

/**
 * 백엔드 뉴스 2차 기능 (영훈, 12-1~2 배포 예정). 배포 뒤 .env에 VITE_NEWS_V2=on으로 켠다 (mock은 늘 켬)
 * - GET /api/news?sort=views → 최근 7일 기사 중 많이 눌린 순, 항목에 clickCount
 * - POST /api/news/{id}/click → 204 (누가 눌렀는지·IP는 저장 안 함, 서버는 IP당 분당 상한만)
 * - GET /api/news?q= → 제목·한국어 제목·요약 검색
 */
export const NEWS_V2_ON = IS_MOCK || import.meta.env.VITE_NEWS_V2 === 'on'
export const NEWS_SORTS = [
  { key: 'latest', label: '최신순' },
  ...(NEWS_V2_ON ? [{ key: 'views', label: '조회순' }] : []),
]

/** 기사 썸네일 스위치: 문제가 생기면 .env에 VITE_NEWS_THUMBS=off → 모두 팀 엠블럼 (백엔드 스위치와 별도) */
export const NEWS_THUMBS_ON = import.meta.env.VITE_NEWS_THUMBS !== 'off'

/** 기사 한 건을 화면에 쓸 안전한 값으로 (제목은 한국어 제목 → 원문 제목 순, 링크·사진은 http(s)일 때만) */
export function newsView(n) {
  const title = plainText(n.title)
  const titleKo = plainText(n.titleKo)
  return {
    headline: titleKo || title,
    orig: titleKo ? title : '',
    summary: plainText(n.summaryKo),
    href: externalHref(n.url),
    image: NEWS_THUMBS_ON ? externalHref(n.thumbnailUrl) : null,   // 백엔드 thumbnailUrl (없으면 null → 팀 엠블럼)
    source: NEWS_SOURCE[n.source] ?? plainText(n.source),
  }
}

export const hasTeam = (n, teamId) => (n.teams ?? []).some((t) => t.id === teamId)

/** 검색: 제목(한국어·원문)·요약·팀 이름(한글·영문·약칭) 안에 검색어가 있으면 (대소문자 무시) */
export function matchesQuery(n, query) {
  const q = query.trim().toLowerCase()
  if (!q) return true
  const v = newsView(n)
  const teamWords = (n.teams ?? []).flatMap((t) => [shortName(t), t.nameKo, t.shortName, t.name, t.tla])
  return [v.headline, v.orig, v.summary, ...teamWords].some((s) => typeof s === 'string' && s.toLowerCase().includes(q))
}

/**
 * 추천 기사 (최대 limit개)
 * 1) 응원 팀의 다음 상대 기사 (응원 팀이 같이 나오는 기사는 응원 팀 칸에 있으니 뺀다)
 * 2) 모자라면 많이 본 기사(조회순을 켰을 때) → 최신 기사 (응원 팀 기사·이미 고른 기사 제외)
 * reason은 왜 추천했는지 붙이는 꼬리표
 */
export function recommend({ favId, opponent, opponentNews = [], popular = [], latest = [], exclude = [], limit = 3 }) {
  const picked = []
  const seen = new Set(exclude)
  const add = (n, reason) => {
    if (picked.length >= limit || seen.has(n.id) || (favId && hasTeam(n, favId))) return
    seen.add(n.id)
    picked.push({ n, reason })
  }
  if (opponent) opponentNews.forEach((n) => add(n, `다음 상대 · ${shortName(opponent)}`))
  popular.forEach((n) => add(n, '많이 본 기사'))
  latest.forEach((n) => add(n, '최신 기사'))
  return picked
}

const CLICKED_KEY = 'news:clicked'   // {day: 'YYYY-MM-DD'(한국 날짜), ids: [...]} 오늘 센 기사만 남긴다

/**
 * 기사 클릭 수 +1 (조회순용). 같은 브라우저에서는 기사마다 하루 한 번만 보낸다 (서버는 IP당 분당 상한만 걸어서)
 * 링크가 새 탭으로 열리기 직전에 부르고, sendBeacon이라 화면이 넘어가도 요청이 끊기지 않는다
 */
export function countClick(id) {
  if (!NEWS_V2_ON || id == null) return
  const day = kstDateKey(new Date().toISOString())
  const saved = store.get(CLICKED_KEY, null)
  const ids = saved?.day === day && Array.isArray(saved.ids) ? saved.ids : []
  if (ids.includes(id)) return
  store.set(CLICKED_KEY, { day, ids: [...ids, id] })
  if (IS_MOCK) {
    api.newsClick(id).catch(() => {})
    return
  }
  const url = `/api/news/${encodeURIComponent(id)}/click`
  try {
    if (navigator.sendBeacon?.(url)) return
  } catch {
    /* sendBeacon을 못 쓰면 아래 fetch로 */
  }
  fetch(url, { method: 'POST', keepalive: true }).catch(() => {})
}
