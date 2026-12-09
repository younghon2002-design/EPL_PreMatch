// 예측 features 읽기. 모델마다 키가 다르고 빈 값은 null이라(conventions '예측 표시와 인정 규칙'), 없는 키를 견딘다
//   elo-baseline-v1: {eloHome, eloAway, eloDiff}  ·  xg-poisson-v1: + xgHome, xgAway, attHome, dfnHome, attAway, dfnAway, pOver25, likelyScore
//   features가 null인 예측도 있다
import { summarize } from './poisson.js'

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null)

/** 화면에서 쓰는 값만 골라 숫자인지 확인한다. 없으면 각 값이 null */
export function readFeatures(f) {
  const x = f && typeof f === 'object' ? f : {}
  const out = {
    xgHome: num(x.xgHome), xgAway: num(x.xgAway),
    attHome: num(x.attHome), attAway: num(x.attAway),
    dfnHome: num(x.dfnHome), dfnAway: num(x.dfnAway),
    eloHome: num(x.eloHome), eloAway: num(x.eloAway),
    pOver25: num(x.pOver25),
    likelyScore: typeof x.likelyScore === 'string' && /^\d+-\d+$/.test(x.likelyScore) ? x.likelyScore : null,
  }
  out.hasXg = out.xgHome != null && out.xgAway != null && out.xgHome > 0 && out.xgAway > 0
  out.hasElo = out.eloHome != null && out.eloAway != null
  return out
}

/** 예상 득점 "1.32 : 1.13" (없으면 null) */
// 예상 득점은 소수 첫째 자리까지 (12-09 시안)
export const xgText = (f) => (f?.hasXg ? `${f.xgHome.toFixed(1)} : ${f.xgAway.toFixed(1)}` : null)

/** 예상 득점으로 스코어 확률을 다시 계산 (xG가 없으면 null) */
export const scoreSummary = (f) => (f?.hasXg ? summarize(f.xgHome, f.xgAway) : null)
