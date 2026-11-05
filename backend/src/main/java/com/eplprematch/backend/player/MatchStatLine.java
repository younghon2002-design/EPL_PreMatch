package com.eplprematch.backend.player;

import java.math.BigDecimal;

/**
 * 한 경기의 선수 기록 (player_match_stats 한 행).
 */
public record MatchStatLine(boolean started, int minutes, int goals, int assists, int yellowCards, int redCards,
		int saves, Short bps, BigDecimal xg, BigDecimal xa) {

	public static MatchStatLine from(PlayerMatchStat s) {
		return new MatchStatLine(s.isStarted(), s.getMinutes(), s.getGoals(), s.getAssists(), s.getYellowCards(),
				s.getRedCards(), s.getSaves(), s.getBps(), s.getXg(), s.getXa());
	}

}
