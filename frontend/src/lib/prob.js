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

/** 보상 배수 = 1 ÷ (확률 × (1 + 마진 5%)). 예측 게임 포인트 계산용 숫자이며 실제 돈과 무관 (MULTIPLIER_NOTICE와 같이 쓴다) */
export function toMultiplier(p, margin = 0.05) {
  if (!p) return null
  return Math.round((1 / (p * (1 + margin))) * 100) / 100
}

/** 확률 변화 기록 사유 코드 → 화면 문구 (서버는 FIRST·UPDATE 코드만 준다) */
const HISTORY_REASON = { FIRST: '첫 예측 공개', UPDATE: '새 경기 결과 반영' }
export const historyReason = (code) => HISTORY_REASON[code] ?? code ?? ''

export const MULTIPLIER_NOTICE = '보상 배수는 모델 확률로 만든 예측 게임 포인트용 숫자입니다. 실제 돈과 연결되지 않습니다'


/** 0.0213 → '2.1%' · 0.0004 → '<0.1%' · 0.43 → '43%' */
export function fmtPct(p) {
  if (p === null || p === undefined) return '—'
  if (p === 0) return '0%'
  if (p > 0 && p < 0.001) return '<0.1%'
  if (p < 0.1) return `${(p * 100).toFixed(1)}%`
  return `${Math.round(p * 100)}%`
}

/** 0이 아닌 가장 높은 확률의 결과 */
export function topOutcome(pred) {
  if (!pred) return null
  const arr = [['HOME', pred.pHome], ['DRAW', pred.pDraw], ['AWAY', pred.pAway]]
  return arr.sort((a, b) => b[1] - a[1])[0][0]
}

export const probOf = (pred, outcome) => (outcome === 'HOME' ? pred.pHome : outcome === 'DRAW' ? pred.pDraw : pred.pAway)
