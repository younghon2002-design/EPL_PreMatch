package com.eplprematch.backend.match;

import java.math.BigDecimal;
import java.math.RoundingMode;

/**
 * 예측 게임 보상 배수 {home, draw, away} (C2, 가상 포인트 전용 숫자로 실제 돈과 무관).
 * <p>
 * 배수 = 1 ÷ (확률 × 1.05)을 소수 둘째 자리로 반올림한다. 프론트 {@code toMultiplier}(frontend/src/lib/prob.js)와 같은 double
 * 연산이라 같은 확률이면 같은 값이 나온다. 확률이 0 이하이거나 없으면 null. 예측을 저장한 순간의 값을 고정해 쓴다.
 * <p>
 * 맞혔을 때 받는 포인트 = floor(참여 포인트 × 배수)를 정수로 계산한다(소수 계산 오차 없음. 프론트의 Math.floor(stake * m)은
 * 100 × 1.13 → 112처럼 1P 적게 나오는 조합이 있다).
 */
public record RewardMultiplier(BigDecimal home, BigDecimal draw, BigDecimal away) {

	/** 1.05: 마진 5%. 기대값이 약 −5%라 모델 기준선은 보통 마이너스 */
	static final double MARGIN = 0.05;

	/** 확률 하나 → 배수 (scale 2), 확률이 없거나 0 이하면 null */
	public static BigDecimal of(BigDecimal probability) {
		if (probability == null || probability.signum() <= 0) {
			return null;
		}
		double p = probability.doubleValue();
		long cents = Math.round((1 / (p * (1 + MARGIN))) * 100);
		return BigDecimal.valueOf(cents, 2);
	}

	/** 표시용 예측 → 세 결과의 배수, 예측이 없으면 null */
	public static RewardMultiplier of(BigDecimal pHome, BigDecimal pDraw, BigDecimal pAway) {
		return new RewardMultiplier(of(pHome), of(pDraw), of(pAway));
	}

	/** 결과 하나의 배수 */
	public BigDecimal of(Outcome outcome) {
		return switch (outcome) {
			case HOME -> home;
			case DRAW -> draw;
			case AWAY -> away;
		};
	}

	/** floor(참여 포인트 × 배수), 정수 계산 */
	public static int payout(int stake, BigDecimal multiplier) {
		long cents = multiplier.setScale(2, RoundingMode.UNNECESSARY).unscaledValue().longValueExact();
		return Math.toIntExact(Math.floorDiv(stake * cents, 100L));
	}

}
