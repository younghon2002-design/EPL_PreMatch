// 확률 표시. API의 pHome·pDraw·pAway는 0~1(합 1)이고, 퍼센트 변환은 프론트가 한다 (conventions.md)

/**
 * 세 확률을 정수 퍼센트로 바꾸되 합이 항상 100이 되게 한다 (최대 나머지 방식).
 * 그냥 반올림하면 33.4·33.3·33.3 → 33·33·33 = 99처럼 합이 어긋난다
 */
export function toPercents(probs) {
  const raw = probs.map((p) => p * 100)
  const floors = raw.map(Math.floor)
  let rest = 100 - floors.reduce((a, b) => a + b, 0)
  const order = raw
    .map((v, i) => ({ i, frac: v - Math.floor(v) }))
    .sort((a, b) => b.frac - a.frac || a.i - b.i)
  const out = [...floors]
  for (const { i } of order) {
    if (rest <= 0) break
    out[i] += 1
    rest -= 1
  }
  return out
}

/** prediction 객체 → [홈, 무, 원정] 퍼센트. 예측이 없으면 null */
export function predictionPercents(prediction) {
  if (!prediction) return null
  return toPercents([prediction.pHome, prediction.pDraw, prediction.pAway])
}

/**
 * 참고용 배당 = 1 ÷ (확률 × (1 + 마진)). 표시 여부는 stage-4 '정할 것 3' 확정 전이라 기본으로 쓰지 않는다
 */
export function toOdds(p, margin = 0.05) {
  if (!p) return null
  return Math.round((1 / (p * (1 + margin))) * 100) / 100
}
