package com.eplprematch.backend.match;

import java.time.Instant;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 경기 목록·팀 상세·선수 페이지 남은 경기·경기 상세에서 쓰는 경기 요약. prediction은 표시용 예측(DisplayPredictionService), 없으면 null.
 */
public record MatchSummary(Integer id, Short season, Short matchday, Instant kickoffAt, String status, TeamSummary home,
		TeamSummary away, Short homeScore, Short awayScore, DisplayPrediction prediction) {

}
