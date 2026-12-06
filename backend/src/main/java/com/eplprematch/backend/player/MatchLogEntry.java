package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.Map;

import com.eplprematch.backend.match.Match;
import com.eplprematch.backend.player.PlayerMatchStatRepository.StatWithMatch;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 선수의 경기 한 줄 (라인업 서랍 recent, 선수 페이지 matchLog 공통). homeAway는 그 경기 당시 소속(team_id) 기준.
 * rating은 그 경기 API-Football 평점(V17, RatingQuery). 평점이 없거나 선수 짝(apifootball_id)이 없으면 null
 */
public record MatchLogEntry(Integer matchId, Short matchday, Instant kickoffAt, String status, TeamSummary opponent,
		String homeAway, Short homeScore, Short awayScore, MatchStatLine stats, BigDecimal rating) {

	static MatchLogEntry from(StatWithMatch row, Map<Integer, TeamSummary> teamById,
			Map<Integer, BigDecimal> ratingByMatch) {
		Match m = row.match();
		boolean home = m.getHomeTeamId().equals(row.stat().getTeamId());
		Integer opponentId = home ? m.getAwayTeamId() : m.getHomeTeamId();
		return new MatchLogEntry(m.getMatchId(), m.getMatchday(), m.getKickoffAt(), m.getStatus(),
				teamById.get(opponentId), home ? "HOME" : "AWAY", m.getHomeScore(), m.getAwayScore(),
				MatchStatLine.from(row.stat()), ratingByMatch.get(m.getMatchId()));
	}

}
