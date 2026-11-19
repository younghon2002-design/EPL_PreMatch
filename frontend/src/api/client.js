// API 호출 공통. 응답 규칙은 docs/api/conventions.md
// - 성공: JSON 그대로 (목록은 {items: [...]})
// - 오류: ProblemDetail {title, status, detail, instance}
// mock 모드(`npm run dev:mock`)에서는 서버 대신 src/api/mock의 가짜 응답을 쓴다

import { mockFetch } from './mock/index.js'

export const IS_MOCK = import.meta.env.MODE === 'mock'

export class ApiError extends Error {
  constructor(status, title, detail) {
    super(detail || title || `HTTP ${status}`)
    this.status = status
    this.title = title
    this.detail = detail
  }
}

/** 네트워크 실패는 status 0 */
export async function request(path, { method = 'GET', body, signal } = {}) {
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
  if (!res.ok) throw new ApiError(res.status, data?.title, data?.detail)
  return data
}

/** 화면에 보여줄 오류 문구 */
export function errorMessage(error) {
  if (!(error instanceof ApiError)) return '알 수 없는 오류가 났어요. 잠시 뒤 다시 시도해 주세요.'
  if (error.status === 0) return '서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.'
  if (error.status === 404) return '찾는 정보가 없어요.'
  if (error.status === 409) return '투표가 마감된 경기예요.'
  if (error.status === 400) return '요청이 올바르지 않아요.'
  return '데이터를 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.'
}
