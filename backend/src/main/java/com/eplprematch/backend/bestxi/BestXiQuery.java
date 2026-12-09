package com.eplprematch.backend.bestxi;

import java.math.BigDecimal;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.stereotype.Repository;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import com.eplprematch.backend.bestxi.UsualPosition.Slot;

/**
 * 베스트 11(V17 best_xi_rounds·best_xi_players)을 읽는다. 저장된 값은 바뀌지 않는다(적재는 한 번 넣고 고정). 이름·사진·등번호는
 * players에서 읽는다. 12-09부터 선수마다 그 라운드 경기 평점(current_match_player_ratings)과 평소 자리를 붙이려고 그 라운드 경기의
 * 평점·이번 시즌 실제 라인업(lineups kind actual)도 읽는다.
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

	private static final String DEADLINE = "SELECT deadline_at FROM best_xi_rounds WHERE season = ? AND round = ?";

	// 그 라운드 경기의 평점. 경기·팀마다 가장 새 원본의 행만 보이는 뷰 (RatingQuery와 같다)
	private static final String RATINGS = """
			SELECT r.apifootball_player_id, r.rating
			FROM current_match_player_ratings r JOIN matches m ON m.match_id = r.match_id
			WHERE m.season = ? AND m.status = 'FINISHED' AND %s AND r.apifootball_player_id IN (%s)
			""";

	// 그 라운드까지(앞 라운드 마감 전 + 그 라운드 경기)의 실제 라인업 중 대상 선수가 슬롯에 있는 행만. 슬롯 → 선수는 UsualPosition이 정한다
	private static final String ACTUAL_LINEUPS = """
			SELECT l.players::text
			FROM lineups l JOIN matches m ON m.match_id = l.match_id
			WHERE l.kind = 'actual' AND m.season = ? AND m.status = 'FINISHED' AND (m.kickoff_at < ? OR %s)
			  AND EXISTS (SELECT 1 FROM jsonb_array_elements(l.players) s
			              WHERE s ->> 'player_id' IN (%s) %s)
			ORDER BY m.kickoff_at, l.match_id, l.team_id
			""";

	private static final JsonMapper JSON = JsonMapper.builder().build();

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

	/**
	 * FPL 라운드 N의 경기 (matches를 m으로 쓴 조건). DB에는 경기별 FPL 라운드가 없어 저장된 마감 시각으로 가른다: 다음 라운드(N+1)가 저장돼
	 * 있으면 [마감 N, 마감 N+1) 구간, 없으면(N이 최신) 마감 N 뒤이면서 matchday ≤ N(진행 중인 N+1 경기가 섞이지 않게). FPL 경기는 그
	 * 라운드 마감 구간 안에 있다(11-10 원본 380경기 확인)
	 */
	record RoundWindow(int round, Instant from, Instant to) {

		String sql() {
			return (to != null) ? "(m.kickoff_at >= ? AND m.kickoff_at < ?)" : "(m.kickoff_at >= ? AND m.matchday <= ?)";
		}

		List<Object> args() {
			return (to != null) ? List.of(at(from), at(to)) : List.of(at(from), round);
		}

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

	/** 저장된 라운드의 마감 시각 (없으면 empty) */
	Optional<Instant> deadline(int season, int round) {
		return jdbc.query(DEADLINE, (rs, i) -> rs.getObject(1, OffsetDateTime.class).toInstant(), season, round)
			.stream()
			.findFirst();
	}

	/** 그 라운드 경기의 {API-Football 선수 id: [평점 또는 null, ...]} (한 경기에 한 값) */
	Map<Integer, List<BigDecimal>> ratings(int season, RoundWindow window, Collection<Integer> apifootballIds) {
		Map<Integer, List<BigDecimal>> out = new HashMap<>();
		if (apifootballIds.isEmpty()) {
			return out;
		}
		List<Object> args = new ArrayList<>();
		args.add(season);
		args.addAll(window.args());
		args.addAll(apifootballIds);
		jdbc.query(RATINGS.formatted(window.sql(), marks(apifootballIds.size())),
				(RowCallbackHandler) (rs) -> out.computeIfAbsent(rs.getInt(1), (k) -> new ArrayList<>())
					.add(rs.getBigDecimal(2)),
				args.toArray());
		return out;
	}

	/** 그 라운드까지의 실제 라인업(경기마다 한 팀) 중 대상 선수(player_id 또는 apifootball_id)가 슬롯에 있는 것, 킥오프 순 */
	List<List<Slot>> actualLineups(int season, RoundWindow window, Collection<Integer> playerIds,
			Collection<Integer> apifootballIds) {
		if (playerIds.isEmpty()) {
			return List.of();
		}
		List<Object> args = new ArrayList<>();
		args.add(season);
		args.add(at(window.from()));
		args.addAll(window.args());
		playerIds.forEach((id) -> args.add(String.valueOf(id)));
		String api = "";
		if (!apifootballIds.isEmpty()) {
			api = "OR s ->> 'apifootball_id' IN (" + marks(apifootballIds.size()) + ")";
			apifootballIds.forEach((id) -> args.add(String.valueOf(id)));
		}
		String sql = ACTUAL_LINEUPS.formatted(window.sql(), marks(playerIds.size()), api);
		return jdbc.query(sql, (rs, i) -> slots(rs.getString(1)), args.toArray());
	}

	private static List<Slot> slots(String players) {
		JsonNode array = JSON.readTree(players);
		if (!array.isArray()) {
			return Collections.emptyList();
		}
		List<Slot> out = new ArrayList<>();
		for (JsonNode s : array) {
			JsonNode grid = s.get("grid");
			out.add(new Slot(intOrNull(s.get("player_id")), intOrNull(s.get("apifootball_id")),
					(grid != null && grid.isString()) ? grid.asString() : null));
		}
		return out;
	}

	private static Integer intOrNull(JsonNode node) {
		return (node != null && node.isIntegralNumber()) ? node.asInt() : null;
	}

	private static String marks(int n) {
		return String.join(", ", Collections.nCopies(n, "?"));
	}

	private static OffsetDateTime at(Instant instant) {
		return instant.atOffset(ZoneOffset.UTC);
	}

	private static Short shortOrNull(ResultSet rs, String column) throws SQLException {
		short value = rs.getShort(column);
		return rs.wasNull() ? null : value;
	}

}
