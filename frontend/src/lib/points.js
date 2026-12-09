// 예측 게임 포인트 규칙 (가상 포인트: 무료로만 받고 충전·환전·선물 불가, 치장에서만 사용)
// 용어: 참여 포인트(예측에 쓰는 포인트) × 보상 배수 = 맞혔을 때 받는 포인트
import { toMultiplier } from './prob.js'

export const SIGNUP_BONUS = 1000
export const CHECKIN_BONUS = 50
export const WEEKLY_REFILL = 300 // 0P가 되면 매주 월요일 다시 지급
export const REFILL_BELOW = 50 // 이보다 적고 결과를 기다리는 경기 예측이 없으면 매주 다시 지급
export const DEFAULT_STAKE = 100 // 예측당 참여 포인트 처음 값
export const MIN_MATCH_STAKE = 10
export const MATCH_STAKE_STEP = 10 // 예측당 참여 포인트: 10P 단위로 10~50,000P, 직접 입력 (12-09 시안. 시즌 예측도 같은 범위)
export const MAX_MATCH_STAKE = 50000
export const SEASON_MAX_MULTIPLIER = 50 // 시즌 특별 예측 보상 배수 상한 (11-30 규칙 변경)

/** 맞혔을 때 받는 포인트 = 참여 포인트 × 보상 배수 (참여 포인트 포함, 소수점 버림) */
// 서버와 같은 정수 계산 (소수 곱셈은 100 × 1.13 = 112.99… → 112가 된다. 서버는 113)
export const payout = (stake, multiplier) => Math.floor((stake * Math.round(multiplier * 100)) / 100)

/** 확률(0~1) → 화면에 보이는 보상 배수(소수 둘째 자리). 예측한 시점 값으로 고정해 정산한다 */
export const multiplierOf = (p) => toMultiplier(p)

/** 시즌 특별 예측 배수: 확률이 아주 낮은 팀도 최대 ×50 */
export const seasonMultiplierOf = (p) => Math.min(multiplierOf(p), SEASON_MAX_MULTIPLIER)

/** 예측당 참여 포인트가 규칙에 맞는지 (10P 단위, 10~50,000P) */
export const isMatchStake = (n) => Number.isInteger(n) && n >= MIN_MATCH_STAKE && n <= MAX_MATCH_STAKE && n % MATCH_STAKE_STEP === 0

/** 2.354 → '×2.35' */
export const fmtX = (m) => (m ? `×${m.toFixed(2)}` : '—')

export const fmtP = (n) => `${Math.round(n).toLocaleString('ko-KR')}P`

/** +1,234P · −80P · 0P */
export const fmtProfit = (n) => (n > 0 ? '+' : n < 0 ? '−' : '') + fmtP(Math.abs(n))

export const POINTS_NOTICE = '포인트는 시작 보상·출석·예측 적중으로만 받습니다. 돈으로 충전하거나 현금·상품으로 바꿀 수 없고, 다른 사람에게 보낼 수 없습니다'
