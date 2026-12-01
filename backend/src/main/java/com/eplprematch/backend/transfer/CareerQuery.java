package com.eplprematch.backend.transfer;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 선수 경력(V16 player_careers, 위키데이터 P54, 결정 ⑩). 응답은 연도 수준이다.
 *
 * <ul>
 * <li>위키데이터와 짝이 없는 선수(players.wikidata_id NULL)는 빈 목록이다. 지금 소속은 선수 페이지 player.team으로 보인다</li>
 * <li>순서: 시작이 이른 순(없으면 뒤) → 끝 → 문장 id. 원본에서 사라진 문장(removed_at)은 뺀다</li>
 * <li>current: 지금 FPL 팀과 같은 구단의 끝 없는 1군 문장 중 가장 늦게 시작한 것 하나. 없으면(위키데이터에 이번 이적이 아직
 * 없음) 지금 소속 줄을 하나 붙인다: 시작 연도는 FPL 합류일, 없으면 그 팀으로 들어온 가장 최근 위키백과 이적 날짜, 임대 여부는 그
 * 이적의 종류. status u(팀을 떠난 선수, FPL 팀이 옛 팀으로 남는다)는 어느 줄도 current가 아니고 지금 소속 줄도 붙이지 않는다
 * (리뷰 L8과 후속: 위키데이터에 옛 팀 문장이 끝 없이 남아 있어도)</li>
 * <li>teamNameKo: 우리 팀이면 teams.name_ko, 다른 구단이면 위키데이터 한국어 라벨(없으면 null)</li>
 * </ul>
 */
@Repository
public class CareerQuery {

	/** FPL status u: 팀을 떠남(이적·임대·계약 해지). FPL team_id가 옛 팀으로 남는다 */
	private static final String LEFT_STATUS = "u";

	private static final String PLAYER = """
			SELECT team_id, wikidata_id, team_join_date, status FROM players WHERE player_id = ?""";

	private static final String ROWS = """
			SELECT team_id, team_name, team_name_ko, starts_on, ends_on, is_loan, is_youth
			FROM player_careers
			WHERE player_id = ? AND removed_at IS NULL
			ORDER BY starts_on NULLS LAST, ends_on NULLS LAST, statement_id
			""";

	private static final String LATEST_IN = """
			SELECT transfer_date, kind FROM transfers
			WHERE player_id = ? AND to_team_id = ? AND removed_at IS NULL
			ORDER BY transfer_date DESC, transfer_id DESC
			LIMIT 1
			""";

	private final JdbcTemplate jdbc;

	CareerQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/**
	 * 선수 페이지 career 한 줄. 연도는 위키데이터 날짜의 연도(정밀도가 연·월·일이라 연도는 늘 있다). toYear null은 끝을 모르거나
	 * 지금 소속
	 */
	public record CareerEntry(Integer fromYear, Integer toYear, TeamSummary team, String teamName, String teamNameKo,
			boolean loan, boolean youth, boolean current) {

	}

	private record Row(Integer teamId, String teamName, String teamNameKo, LocalDate startsOn, LocalDate endsOn,
			boolean loan, boolean youth) {

	}

	public List<CareerEntry> forPlayer(int playerId, Map<Integer, TeamSummary> teamById) {
		List<Map<String, Object>> found = jdbc.queryForList(PLAYER, playerId);
		if (found.isEmpty() || found.get(0).get("wikidata_id") == null) {
			return List.of();
		}
		Integer teamId = (Integer) found.get(0).get("team_id");
		LocalDate joined = toDate(found.get(0).get("team_join_date"));
		boolean left = LEFT_STATUS.equals(found.get(0).get("status"));
		List<Row> rows = jdbc.query(ROWS,
				(rs, i) -> new Row(rs.getObject("team_id", Integer.class), rs.getString("team_name"),
						rs.getString("team_name_ko"), rs.getObject("starts_on", LocalDate.class),
						rs.getObject("ends_on", LocalDate.class), rs.getBoolean("is_loan"), rs.getBoolean("is_youth")),
				playerId);
		// current는 FPL 지금 팀이고 status가 u가 아닐 때만. 떠난 선수는 위키데이터에 옛 팀 문장이 끝 없이 남아 있어도
		// current가 아니다 (리뷰 L8 후속)
		int current = -1;
		for (int i = 0; i < rows.size() && !left; i++) {
			Row r = rows.get(i);
			if (teamId.equals(r.teamId()) && r.endsOn() == null && !r.youth()) {
				current = i;
			}
		}
		List<CareerEntry> career = new ArrayList<>();
		for (int i = 0; i < rows.size(); i++) {
			Row r = rows.get(i);
			TeamSummary team = (r.teamId() == null) ? null : teamById.get(r.teamId());
			career.add(new CareerEntry(year(r.startsOn()), year(r.endsOn()), team, r.teamName(),
					(team != null) ? team.nameKo() : r.teamNameKo(), r.loan(), r.youth(), i == current));
		}
		// status u(팀을 떠남)는 FPL 팀이 옛 팀이라 지금 소속 줄을 붙이지 않는다 (리뷰 L8)
		if (current < 0 && !left) {
			career.add(currentFromFpl(playerId, teamId, joined, teamById.get(teamId)));
		}
		return career;
	}

	private CareerEntry currentFromFpl(int playerId, Integer teamId, LocalDate joined, TeamSummary team) {
		List<Map<String, Object>> latest = jdbc.queryForList(LATEST_IN, playerId, teamId);
		LocalDate moved = latest.isEmpty() ? null : toDate(latest.get(0).get("transfer_date"));
		boolean loan = !latest.isEmpty() && "loan".equals(latest.get(0).get("kind"));
		LocalDate from = (joined != null) ? joined : moved;
		return new CareerEntry(year(from), null, team, (team != null) ? team.name() : null,
				(team != null) ? team.nameKo() : null, loan, false, true);
	}

	private static Integer year(LocalDate day) {
		return (day == null) ? null : day.getYear();
	}

	private static LocalDate toDate(Object value) {
		if (value instanceof LocalDate d) {
			return d;
		}
		if (value instanceof java.sql.Date d) {
			return d.toLocalDate();
		}
		return null;
	}

}
