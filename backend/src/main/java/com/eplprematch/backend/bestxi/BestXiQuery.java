package com.eplprematch.backend.bestxi;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * 베스트 11(V17 best_xi_rounds·best_xi_players)을 읽는다. 저장된 값은 바뀌지 않는다(적재는 한 번 넣고 고정). 이름·사진·등번호는
 * players에서 읽는다.
 */
@Repository
class BestXiQuery {

	private static final String ROUNDS = "SELECT round FROM best_xi_rounds WHERE season = ? ORDER BY round";

	private static final String HEADER = """
			SELECT top_player_id, top_points, deadline_at FROM best_xi_rounds WHERE season = ? AND round = ?
			""";

	private static final String PLAYER_COLUMNS = "p.player_id, p.web_name, p.name_ko, p.apifootball_id, "
			+ "p.shirt_number";

	private static final String PICKS = "SELECT b.slot, b.points, b.position, b.team_id, " + PLAYER_COLUMNS + """
			 FROM best_xi_players b
			JOIN players p ON p.player_id = b.player_id
			WHERE b.season = ? AND b.round = ?
			ORDER BY b.slot
			""";

	private static final String PLAYER = "SELECT p.position, p.team_id, " + PLAYER_COLUMNS
			+ " FROM players p WHERE p.player_id = ?";

	// 정렬: 횟수 → 점수 합 → 이름 → id. position은 (필터 안에서) 마지막 선정 당시 포지션, team은 지금 소속
	private static final String SELECTIONS = """
			SELECT count(*) AS selections, sum(b.points) AS points, max(b.round) AS last_round,
			       (array_agg(b.position ORDER BY b.round DESC))[1] AS position, p.team_id,
			""" + PLAYER_COLUMNS + """

			FROM best_xi_players b
			JOIN players p ON p.player_id = b.player_id
			WHERE b.season = ? %s
			GROUP BY p.player_id, p.web_name, p.name_ko, p.apifootball_id, p.shirt_number, p.team_id
			ORDER BY selections DESC, points DESC, p.web_name, p.player_id
			LIMIT ?
			""";

	private final JdbcTemplate jdbc;

	BestXiQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** 저장된 선수 칸 (players 값). position·teamId는 쓰는 쪽이 스냅숏이나 지금 값을 넣는다 */
	record PlayerRow(Integer id, String webName, String nameKo, Integer apifootballId, Short shirtNumber,
			String position, Integer teamId) {

		static PlayerRow of(ResultSet rs, String position, Integer teamId) throws SQLException {
			return new PlayerRow(rs.getInt("player_id"), rs.getString("web_name"), rs.getString("name_ko"),
					(Integer) rs.getObject("apifootball_id"), shortOrNull(rs, "shirt_number"), position, teamId);
		}

	}

	record Header(int topPlayerId, int topPoints, Instant deadlineAt) {

	}

	record PickRow(int slot, int points, PlayerRow player) {

	}

	record SelectionRow(int selections, int points, int lastRound, PlayerRow player) {

	}

	List<Integer> rounds(int season) {
		return jdbc.queryForList(ROUNDS, Integer.class, season);
	}

	Optional<Header> header(int season, int round) {
		return jdbc.query(HEADER, (rs, i) -> new Header(rs.getInt("top_player_id"), rs.getInt("top_points"),
				rs.getObject("deadline_at", OffsetDateTime.class).toInstant()), season, round).stream().findFirst();
	}

	List<PickRow> picks(int season, int round) {
		return jdbc.query(PICKS, (rs, i) -> new PickRow(rs.getInt("slot"), rs.getInt("points"),
				PlayerRow.of(rs, rs.getString("position"), rs.getInt("team_id"))), season, round);
	}

	PlayerRow player(int playerId) {
		return jdbc.queryForObject(PLAYER,
				(rs, i) -> PlayerRow.of(rs, rs.getString("position"), (Integer) rs.getObject("team_id")), playerId);
	}

	/** position이 null이면 모든 포지션, 아니면 그 포지션(GKP·DEF·MID·FWD)으로 뽑힌 기록만 센다 */
	List<SelectionRow> selections(int season, String position, int limit) {
		String sql = SELECTIONS.formatted((position != null) ? "AND b.position = ?" : "");
		Object[] args = (position != null) ? new Object[] { season, position, limit }
				: new Object[] { season, limit };
		return jdbc.query(sql, (rs, i) -> new SelectionRow(rs.getInt("selections"), rs.getInt("points"),
				rs.getInt("last_round"), PlayerRow.of(rs, rs.getString("position"), rs.getInt("team_id"))), args);
	}

	private static Short shortOrNull(ResultSet rs, String column) throws SQLException {
		short value = rs.getShort(column);
		return rs.wasNull() ? null : value;
	}

}
