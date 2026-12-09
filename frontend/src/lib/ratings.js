// 선수 평점 (API-Football games.rating, 12-05). 0 초과 10 이하, null이면 평점 없음(짧게 뛰었거나 짝 없음)
// 색 구간 (시안 12-09): 8.0 이상 아주 좋음 · 7점대 좋음 · 6점대 보통 · 6.0 미만 아쉬움

export const RATING_TONES = [
  { key: 'great', min: 8, label: '아주 좋음', range: '8.0+' },
  { key: 'good', min: 7, label: '좋음', range: '7.0+' },
  { key: 'ok', min: 6, label: '보통', range: '6.0+' },
  { key: 'poor', min: -Infinity, label: '아쉬움', range: '6.0 미만' },
]

/** 평점 → 색 구간 {key, label} (null이면 null) */
export const ratingTone = (r) => (r == null ? null : RATING_TONES.find((t) => r >= t.min))

/** 8.1 → '8.1' (소수 첫째 자리), null → '—' */
export const fmtRating = (r) => (r == null ? '—' : Number(r).toFixed(1))
