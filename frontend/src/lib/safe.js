// 서버가 주는 외부 글(AI 번역·요약, RSS 제목)과 외부 링크를 안전하게 쓰기
// - 글은 React 텍스트로만 그린다 (dangerouslySetInnerHTML 금지). 문자열이 아니면 문자열로 바꾸고, 비었으면 ''
// - 링크는 http(s) 주소일 때만 건다. javascript:·data: 같은 주소나 깨진 주소면 null → 링크 없이 글만 보여 준다

/** 화면에 그릴 글. null·undefined → '', 문자열이 아니면 String() */
export const plainText = (v) => (typeof v === 'string' ? v : v == null ? '' : String(v))

/** http(s)로 시작하는 올바른 주소면 그 주소, 아니면 null */
export function externalHref(url) {
  if (typeof url !== 'string' || !/^https?:\/\//i.test(url.trim())) return null
  try {
    const u = new URL(url.trim())
    return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : null
  } catch {
    return null
  }
}
