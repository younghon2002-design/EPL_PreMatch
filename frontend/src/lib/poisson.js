// 스코어 확률표 (모델과 같은 방식: 두 팀 득점이 각각 포아송 분포라고 보고 곱한다)
// 경기 상세의 스코어 확률표와 가상 매치업 계산에 쓴다

const MAX = 10

function pmf(lambda) {
  const out = [Math.exp(-lambda)]
  for (let k = 1; k <= MAX; k++) out.push((out[k - 1] * lambda) / k)
  return out
}

/** M[i][j] = 홈 i골, 원정 j골 확률 (0~10골, 합 1로 맞춤) */
export function scoreMatrix(lh, la) {
  const ph = pmf(lh)
  const pa = pmf(la)
  const M = ph.map((x) => pa.map((y) => x * y))
  const sum = M.flat().reduce((a, b) => a + b, 0)
  return M.map((row) => row.map((v) => v / sum))
}

/** 승무패 확률·최빈 스코어·3골 이상 확률 */
export function summarize(lh, la) {
  const M = scoreMatrix(lh, la)
  let pHome = 0
  let pDraw = 0
  let pAway = 0
  let pOver25 = 0
  let best = { i: 0, j: 0, p: 0 }
  M.forEach((row, i) =>
    row.forEach((p, j) => {
      if (i > j) pHome += p
      else if (i === j) pDraw += p
      else pAway += p
      if (i + j >= 3) pOver25 += p
      if (p > best.p) best = { i, j, p }
    }),
  )
  return { pHome, pDraw, pAway, pOver25, likelyScore: `${best.i}-${best.j}`, pLikely: best.p, matrix: M }
}

// 모델 식(model.json): λ = exp(절편 + Σ 계수 × (x − 평균) ÷ 척도)
// x = [log 내 공격력, log 상대 수비력, 내 Elo − 상대 Elo]
function goalRate(part, att, oppDfn, eloDiff) {
  const x = [Math.log(Math.max(att, 0.05)), Math.log(Math.max(oppDfn, 0.05)), eloDiff]
  const z = x.reduce((s, v, k) => s + part.coef[k] * ((v - part.mean[k]) / part.scale[k]), part.intercept)
  return Math.exp(z)
}

/**
 * 두 팀 현재 레이팅으로 예상 득점 계산 (결장 정보는 빠져 있다)
 * neutral: 중립 경기장이면 홈·원정을 바꿔 두 번 계산한 값의 기하평균
 */
export function expectedGoals(model, home, away, neutral = false) {
  const d = home.elo - away.elo
  const lh = goalRate(model.homeGoals, home.att, away.dfn, d)
  const la = goalRate(model.awayGoals, away.att, home.dfn, -d)
  if (!neutral) return [lh, la]
  const lh2 = goalRate(model.awayGoals, home.att, away.dfn, d)
  const la2 = goalRate(model.homeGoals, away.att, home.dfn, -d)
  return [Math.sqrt(lh * lh2), Math.sqrt(la * la2)]
}
