// C1 (백엔드 없이): 프로필·포인트·예측 게임·꾸미기·알림 설정 요청을 브라우저 안에서 처리한다
// - 경기·확률·시즌 시뮬레이션은 평소처럼 서버(또는 mock)에서 읽어 와서 정산·보상 배수 계산에 쓴다
// - C2가 열리면 .env에 VITE_GAME_SERVER=on → 이 주소들도 서버로 보낸다 (브라우저 기록은 옮기지 않고 새로 시작)
import { gameRoutes } from './game.js'
import { currentRound, groupByMatchday } from '../../lib/rounds.js'
import { pickFeatured } from '../../lib/featured.js'

// mock 모드에는 게임 서버가 없다 (같이 켜면 모든 게임 요청이 404) → mock에서는 늘 브라우저(C1)
export const GAME_SERVER = import.meta.env.VITE_GAME_SERVER === 'on' && import.meta.env.MODE !== 'mock'
if (import.meta.env.VITE_GAME_SERVER === 'on' && import.meta.env.MODE === 'mock') {
  console.warn('[EPLPLUS] mock 모드라 VITE_GAME_SERVER=on을 무시하고 브라우저 저장(C1)으로 게임을 돌립니다')
}

const LOCAL_RE = /^\/api\/(profile|shop|game|me\/(wallet|check-in|equipped|alerts))(\/|$)/

/** 이 요청을 브라우저에서 처리하나 */
export function isLocalPath(path) {
  return !GAME_SERVER && LOCAL_RE.test(new URL(path, 'http://local').pathname)
}

// mock 모드가 넣어 주는 것: 샘플 랭킹·참여자 수·체험 계정·예약 닉네임 (실제 모드에는 없음)
let extras = {}
export function configureLocal(x) {
  extras = x ?? {}
}

async function buildContext(get) {
  const [matches, simulation, teams] = await Promise.all([
    get('/api/matches').then((r) => r?.items ?? [], () => []),
    get('/api/simulation').catch(() => null),
    get('/api/teams').then((r) => r?.items ?? [], () => []),
  ])
  const rounds = matches.length ? groupByMatchday(matches) : []
  const round = currentRound(rounds)
  return {
    matches,
    simulation,
    teamsById: Object.fromEntries(teams.map((t) => [t.id, t])),
    gameRound: () => ({ matchday: round?.matchday ?? null, matches: pickFeatured(round) }),
    ...extras,
  }
}

/**
 * get: 서버(또는 mock) GET 함수 (client.js의 request)
 * 반환: {status, body} — client.js가 오류면 ApiError로 바꾼다
 */
export async function localFetch(path, { method = 'GET', body } = {}, get) {
  const url = new URL(path, 'http://local')
  const ctx = await buildContext(get)
  const res = gameRoutes(url.pathname, url.searchParams, method, body, ctx)
  return res ?? { status: 404, body: { title: 'Not Found', status: 404, detail: `${url.pathname} not found` } }
}
