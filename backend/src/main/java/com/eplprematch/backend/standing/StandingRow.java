package com.eplprematch.backend.standing;

import java.time.Instant;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 순위표 한 행 (순위표, 경기 상세 두 팀 비교 공통).
 */
public record StandingRow(Short position, TeamSummary team, Short played, Short won, Short draw, Short lost,
		Short goalsFor, Short goalsAgainst, Short goalDiff, Short points, String form, Instant updatedAt) {

	public static StandingRow from(Standing s, TeamSummary team) {
		return new StandingRow(s.getPosition(), team, s.getPlayed(), s.getWon(), s.getDraw(), s.getLost(),
				s.getGoalsFor(), s.getGoalsAgainst(), s.getGoalDiff(), s.getPoints(), s.getForm(), s.getUpdatedAt());
	}

}
