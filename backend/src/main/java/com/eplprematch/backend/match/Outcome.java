package com.eplprematch.backend.match;

import java.math.BigDecimal;

/**
 * 경기 결과(홈 기준). AI 적중 배지, 모델 성적, AI vs 팬이 모두 이 규칙을 쓴다.
 */
public enum Outcome {

	HOME, DRAW, AWAY;

	/** 팬 최다 득표가 동률일 때 */
	public static final String SPLIT = "SPLIT";

	/** 스코어가 없으면 null */
	public static Outcome of(Short homeScore, Short awayScore) {
		if (homeScore == null || awayScore == null) {
			return null;
		}
		int diff = Integer.compare(homeScore, awayScore);
		return (diff > 0) ? HOME : (diff == 0) ? DRAW : AWAY;
	}

	/** 최대 확률의 결과. 최대값이 같으면 HOME → DRAW → AWAY 순으로 앞의 것 */
	public static Outcome mostLikely(BigDecimal pHome, BigDecimal pDraw, BigDecimal pAway) {
		Outcome best = HOME;
		BigDecimal max = pHome;
		if (pDraw.compareTo(max) > 0) {
			best = DRAW;
			max = pDraw;
		}
		if (pAway.compareTo(max) > 0) {
			best = AWAY;
		}
		return best;
	}

	public static Outcome mostLikely(Prediction p) {
		return mostLikely(p.getPHome(), p.getPDraw(), p.getPAway());
	}

	public BigDecimal probabilityIn(Prediction p) {
		return switch (this) {
			case HOME -> p.getPHome();
			case DRAW -> p.getPDraw();
			case AWAY -> p.getPAway();
		};
	}

	/** 팬 최다 득표: 0표면 null, 최다가 둘 이상이면 "SPLIT", 아니면 HOME·DRAW·AWAY */
	public static String fanPick(int home, int draw, int away) {
		int max = Math.max(home, Math.max(draw, away));
		if (max == 0) {
			return null;
		}
		int leaders = ((home == max) ? 1 : 0) + ((draw == max) ? 1 : 0) + ((away == max) ? 1 : 0);
		if (leaders > 1) {
			return SPLIT;
		}
		return (home == max) ? HOME.name() : (draw == max) ? DRAW.name() : AWAY.name();
	}

}
