package com.eplprematch.backend.match;

import java.math.BigDecimal;
import java.time.Instant;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 경기 목록·팀 상세 남은 경기에서 쓰는 경기 요약. prediction은 설정된 모델의 확률이 없으면 null.
 */
public record MatchSummary(Integer id, Short season, Short matchday, Instant kickoffAt, String status, TeamSummary home,
		TeamSummary away, Short homeScore, Short awayScore, PredictionSummary prediction) {

	public record PredictionSummary(BigDecimal pHome, BigDecimal pDraw, BigDecimal pAway, Instant predictedAt) {

	}

}
