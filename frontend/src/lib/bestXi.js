// 베스트 11 화면 계산 (pages/BestXiPage.jsx). 순수 함수만 둔다

/** 주소의 ?round → 보여 줄 라운드. 1..최신 라운드 안의 정수가 아니면(없음·'99'·'abc') 최신 라운드 (그 뒤로는 못 간다) */
export function pickXiRound(param, latest) {
  if (latest == null) return null
  if (typeof param === 'string' && /^\d+$/.test(param)) {
    const n = Number(param)
    if (n >= 1 && n <= latest) return n
  }
  return latest
}
