package com.eplprematch.backend.match;

import java.time.LocalDate;
import java.util.List;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * 지난 시즌 맞대결 결과(fduk_results, V8). 팀 이름은 teams.fduk_name으로 잇는다. 두 팀 중 fduk_name이 없는 팀이 있으면 조인되는
 * 행이 없어 빈 목록이다(오류 아님).
 */
@Repository
class FdukResultQuery {

	private static final String SQL = """
			SELECT f.season, f.match_date, th.team_id AS home_team_id, ta.team_id AS away_team_id,
			       f.home_score, f.away_score
			FROM fduk_results f
			JOIN teams th ON th.fduk_name = f.home_name
			JOIN teams ta ON ta.fduk_name = f.away_name
			WHERE ((th.team_id = ? AND ta.team_id = ?) OR (th.team_id = ? AND ta.team_id = ?))
			  AND f.season < ?
			  AND f.match_date < ?
			ORDER BY f.match_date DESC
			LIMIT ?
			""";

	private final JdbcTemplate jdbc;

	FdukResultQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/**
	 * 두 팀의 맞대결(홈·원정 무관) 중 season &lt; beforeSeason이고 match_date(영국 날짜) &lt; beforeDate, 최신순 최대 limit개
	 */
	List<PastResult> headToHead(Integer teamA, Integer teamB, Short beforeSeason, LocalDate beforeDate, int limit) {
		return jdbc.query(SQL,
				(rs, i) -> new PastResult(rs.getShort("season"), rs.getObject("match_date", LocalDate.class),
						rs.getInt("home_team_id"), rs.getInt("away_team_id"), rs.getShort("home_score"),
						rs.getShort("away_score")),
				teamA, teamB, teamB, teamA, beforeSeason, beforeDate, limit);
	}

	record PastResult(short season, LocalDate matchDate, int homeTeamId, int awayTeamId, short homeScore,
			short awayScore) {

	}

}
