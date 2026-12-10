package com.eplprematch.backend.team;

import java.util.List;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import com.eplprematch.backend.lineup.UsualPosition;
import com.eplprematch.backend.lineup.UsualPosition.Slot;

/**
 * 시즌 주요 선발의 평소 자리(12-11)용: 그 팀의 이번 시즌 끝난 경기 실제 라인업. 다른 팀(상대 팀, 이적 전 팀) 라인업은 읽지 않는다.
 * 경기마다 한 행(PK match_id·team_id·kind)이라 팀 상세 요청마다 쿼리 1번, 행은 그 팀 끝난 경기 수(최대 38)만큼이다.
 */
@Repository
class TeamActualLineupQuery {

	private static final String ACTUAL_LINEUPS = """
			SELECT l.players::text
			FROM lineups l JOIN matches m ON m.match_id = l.match_id
			WHERE l.kind = 'actual' AND l.team_id = ? AND m.season = ? AND m.status = 'FINISHED'
			ORDER BY m.kickoff_at, l.match_id
			""";

	private final JdbcTemplate jdbc;

	TeamActualLineupQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** 그 팀 이번 시즌 끝난 경기의 실제 라인업 슬롯들, 킥오프 순 */
	List<List<Slot>> forTeam(int teamId, int season) {
		return jdbc.query(ACTUAL_LINEUPS, (rs, i) -> UsualPosition.slots(rs.getString(1)), teamId, season);
	}

}
