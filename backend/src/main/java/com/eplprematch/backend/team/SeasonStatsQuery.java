package com.eplprematch.backend.team;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * 팀 시즌 기록(SeasonStatsService)이 읽는 것. 요청 한 번에 리그 전체 경기·통계 1번, 팀 평점 1번, 그 팀 선수 평점 1번.
 * 대상 경기는 이번 시즌 FINISHED·AWARDED이고 두 점수가 다 있는 경기다(게임 정산 SettlementService와 같은 조건).
 */
@Repository
class SeasonStatsQuery {

	private static final String DONE = """
			m.season = ? AND m.status IN ('FINISHED', 'AWARDED') AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL""";

	private static final String GAMES = """
			SELECT m.match_id, m.kickoff_at, m.home_team_id, m.away_team_id, m.home_score, m.away_score,
			       s.home_stats::text, s.away_stats::text
			FROM matches m LEFT JOIN match_stats s ON s.match_id = m.match_id
			WHERE %s
			""".formatted(DONE);

	// 경기·팀마다 가장 새 원본의 행만 센다: 뷰 current_match_player_ratings(RatingQuery)와 같은 규칙을 묶어서 조인으로 쓴다. 뷰는 행마다
	// 상관 서브쿼리를 돌아 시즌 전체(약 1만 행)에서 느리다(한 시즌 크기 측정 약 74ms → 이 쿼리로 줄임, TeamSeasonStatsTimingTests).
	// 평균은 반올림하지 않는다
	private static final String MATCH_RATINGS = """
			SELECT r.team_id, avg(r.rating)
			FROM match_player_ratings r
			JOIN (SELECT x.match_id, x.team_id, max(x.fetched_at) AS fetched_at
			      FROM match_player_ratings x JOIN matches m ON m.match_id = x.match_id
			      WHERE %s
			      GROUP BY x.match_id, x.team_id) latest
			  ON latest.match_id = r.match_id AND latest.team_id = r.team_id AND latest.fetched_at = r.fetched_at
			WHERE r.rating IS NOT NULL
			GROUP BY r.team_id, r.match_id
			""".formatted(DONE);

	// 선수 페이지와 같은 조인: 이번 시즌 player_match_stats(상태 조건 없음, findSeasonLog) × 선수 짝(apifootball_id)으로 찾은 평점
	private static final String PLAYER_RATINGS = """
			SELECT p.player_id, p.web_name, p.name_ko, p.position, p.apifootball_id, r.rating
			FROM players p
			JOIN player_match_stats s ON s.player_id = p.player_id
			JOIN matches m ON m.match_id = s.match_id AND m.season = ?
			JOIN current_match_player_ratings r ON r.match_id = s.match_id AND r.apifootball_player_id = p.apifootball_id
			WHERE p.team_id = ? AND (p.status IS NULL OR p.status NOT IN ('u', 'n'))
			""";

	private final JdbcTemplate jdbc;

	SeasonStatsQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** 리그 전체 대상 경기와 그 경기 통계 원문(통계 행이 없으면 null) */
	List<Game> games(short season) {
		return jdbc.query(GAMES,
				(rs, i) -> new Game(rs.getInt(1), rs.getObject(2, OffsetDateTime.class).toInstant(), rs.getInt(3),
						rs.getInt(4), rs.getInt(5), rs.getInt(6), rs.getString(7), rs.getString(8)),
				season);
	}

	/** 대상 경기의 (팀, 경기)마다 null이 아닌 평점의 평균 */
	List<MatchRating> matchRatings(short season) {
		return jdbc.query(MATCH_RATINGS, (rs, i) -> new MatchRating(rs.getInt(1), rs.getBigDecimal(2)), season);
	}

	/** 지금 그 팀 스쿼드(u·n 제외) 중 짝이 있는 선수의 이번 시즌 경기 평점 (뛰었지만 평점이 없으면 rating null) */
	List<PlayerRating> playerRatings(int teamId, short season) {
		return jdbc.query(PLAYER_RATINGS,
				(rs, i) -> new PlayerRating(rs.getInt(1), rs.getString(2), rs.getString(3), rs.getString(4),
						rs.getInt(5), rs.getBigDecimal(6)),
				season, teamId);
	}

	record Game(int matchId, Instant kickoffAt, int homeTeamId, int awayTeamId, int homeScore, int awayScore,
			String homeStats, String awayStats) {

	}

	record MatchRating(int teamId, BigDecimal average) {

	}

	record PlayerRating(int playerId, String webName, String nameKo, String position, int apifootballId,
			BigDecimal rating) {

	}

}
