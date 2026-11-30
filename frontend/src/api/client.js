// API 호출 공통. 응답 규칙은 docs/api/conventions.md
// - 성공: JSON 그대로 (목록은 {items: [...]})
// - 오류: ProblemDetail {title, status, detail, instance}
// mock 모드(`npm run dev:mock`)에서는 서버 대신 src/api/mock의 가짜 응답을 쓴다
// 프로필·포인트·예측 게임·상점(C1)은 모드와 관계없이 src/api/local이 브라우저 안에서 처리한다 (VITE_GAME_SERVER=on이면 서버로)

import { mockFetch } from './mock/index.js'
import { mockGameExtras } from './mock/gameDemo.js'
import { configureLocal, isLocalPath, localFetch } from './local/index.js'

export const IS_MOCK = import.meta.env.MODE === 'mock'
if (IS_MOCK) configureLocal(mockGameExtras)

/** 모델 결과 파일(레이팅·시즌 예측·성적)이 아직 없어서 서버가 404를 준 경우 → 화면은 오류 대신 '준비 중' */
export const isNotReady = (error) => error?.status === 404

export class ApiError extends Error {
  constructor(status, title, detail) {
    super(detail || title || `HTTP ${status}`)
    this.status = status
    this.title = title
    this.detail = detail
  }
}

// 같은 GET을 여러 화면이 부를 때(예: 경기 목록) 30초 동안 응답을 다시 쓴다. 쓰기 요청 뒤에는 비운다
const CACHE_MS = 30_000
const cache = new Map()

export function clearCache() {
  cache.clear()
}

/** 네트워크 실패는 status 0 */
export async function request(path, { method = 'GET', body, signal, fresh = false } = {}) {
  if (fresh) return send(path, { method, body, signal })
  if (method !== 'GET') {
    clearCache()
    return send(path, { method, body, signal })
  }
  const hit = cache.get(path)
  if (hit && Date.now() - hit.at < CACHE_MS) return hit.promise
  const promise = send(path, { method, body })
  cache.set(path, { at: Date.now(), promise })
  promise.catch(() => cache.delete(path))
  return abortable(promise, signal)
}

// 공유 응답은 끊지 않고, 이 화면만 기다림을 멈춘다
function abortable(promise, signal) {
  if (!signal) return promise
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(new DOMException('Aborted', 'AbortError'))
    signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    promise.then(resolve, reject)
  })
}

async function send(path, { method, body, signal }) {
  if (isLocalPath(path)) {
    const res = await localFetch(path, { method, body }, (p) => request(p))
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
    if (res.status >= 400) throw new ApiError(res.status, res.body?.title, res.body?.detail)
    return res.body
  }
  if (IS_MOCK) {
    const res = await mockFetch(path, { method, body })
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
    if (res.status >= 400) throw new ApiError(res.status, res.body?.title, res.body?.detail)
    return res.body
  }
  let res
  try {
    res = await fetch(path, {
      method,
      signal,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new ApiError(0, 'Network Error', null)
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    // 게임 서버(C2) 세션이 끝났으면(쿠키 없음·만료) 로그아웃 상태로 (AuthProvider가 듣는다)
    if (res.status === 401) window.dispatchEvent(new Event(PROFILE_EXPIRED))
    throw new ApiError(res.status, data?.title, data?.detail)
  }
  return data
}

/** 서버가 401 profile required를 주면 보내는 이벤트 이름 */
export const PROFILE_EXPIRED = 'eplplus:profile-expired'

/** 화면에 보여줄 오류 문구 */
export function errorMessage(error) {
  if (!(error instanceof ApiError)) return '알 수 없는 오류가 났습니다. 잠시 뒤 다시 시도해 주세요.'
  if (error.status === 0) return '서버에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요.'
  if (error.status === 404) return '찾는 정보가 없습니다.'
  if (error.status === 401) return '프로필이 필요합니다. 시작하기나 복구 코드로 들어와 주세요.'
  if (error.status === 403) return error.detail === 'Origin is not this site' ? '이 사이트 주소에서만 할 수 있습니다.' : '권한이 없습니다.'
  if (error.status === 429) return '요청이 너무 잦습니다. 1분쯤 뒤에 다시 해 주세요.'
  if (error.status === 503) return '지금 요청이 몰렸습니다. 잠시 뒤 다시 해 주세요.'
  if (error.status === 409) return error.detail?.startsWith('Voting') ? '투표가 마감된 경기입니다.' : '마감됐거나 이미 처리된 요청입니다.'
  if (error.status === 400) return '요청이 올바르지 않습니다.'
  return '데이터를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.'
}
