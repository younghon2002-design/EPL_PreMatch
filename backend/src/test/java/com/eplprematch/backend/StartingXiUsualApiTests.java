package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.Map;
import java.util.StringJoiner;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.json.JsonAssert;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 팀 상세 시즌 주요 선발의 usualX·usualY (12-11). 데이터는 dev-seed.sql의 아스널(57) 시즌 주요 선발(4-3-3: GKP Holt, MID Carter
 * 99008·Novak 99009·Brennan, FWD Adams 99013 …)이고, 실제 라인업 grid는 테스트마다 넣고 되돌린다(시드 라인업에는 grid가 없다). 넣는
 * 경기는 player_match_stats가 없어 줄 구성·선수 선정은 시드 그대로다.
 */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class StartingXiUsualApiTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final String CARTER = "$.startingXI.lines.mid[0]";

	private static final String NOVAK = "$.startingXI.lines.mid[1]";

	private static final String ADAMS = "$.startingXI.lines.fwd[0]";

	private static final String HOLT = "$.startingXI.lines.gkp[0]";

	private static final int[] FOUR_FOUR_TWO = { 1, 4, 4, 2 };

	private static final int[] FOUR_TWO_THREE_ONE = { 1, 4, 2, 3, 1 };

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions team57() throws Exception {
		return mvc.perform(get("/api/teams/57")).andExpect(status().isOk());
	}

	@Test
	@Transactional
	void usualPositionIsTheAverageOfThisTeamsActualGrids() throws Exception {
		match(995001, 2026, "2026-09-20T14:00:00Z", "FINISHED");
		match(995002, 2026, "2026-09-27T14:00:00Z", "FINISHED");
		match(995003, 2026, "2026-10-04T14:00:00Z", "FINISHED");
		// 4-4-2: Adams 4:1(x .25, y 1), Carter 3:4(x .875, y 2/3)
		lineup(995001, 57, "actual", FOUR_FOUR_TWO, Map.of("4:1", slot(99013, 910013), "3:4", slot(99008, null)));
		// Adams는 apifootball_id로만 찾는다
		lineup(995002, 57, "actual", FOUR_FOUR_TWO, Map.of("4:1", slot(null, 910013), "3:4", slot(99008, 910008)));
		// 4-2-3-1: Carter 4:3 = 공격형 줄 오른쪽(x 2.5/3, y 3/4), Adams 5:1(x .5, y 1)
		lineup(995003, 57, "actual", FOUR_TWO_THREE_ONE, Map.of("5:1", slot(99013, 910013), "4:3", slot(99008, null)));
		team57()
			// 선수 선정·줄 구성은 그대로
			.andExpect(jsonPath("$.startingXI.lineConfig").value("4-3-3"))
			.andExpect(jsonPath("$.startingXI.formation").isEmpty())
			.andExpect(jsonPath("$.startingXI.lines.mid[*].webName", contains("Carter", "Novak", "Brennan")))
			.andExpect(jsonPath("$.startingXI.lines.fwd[*].webName", contains("Adams", "Ilic", "Mensah")))
			// Adams (.25 + .25 + .5) / 3 = 0.3333 → 0.333, y 1
			.andExpect(jsonPath(ADAMS + ".usualX").value(0.333))
			.andExpect(jsonPath(ADAMS + ".usualY").value(1.0))
			// Carter x (.875 + .875 + .8333) / 3 = 0.8611 → 0.861, y (.6667 + .6667 + .75) / 3 = 0.6944 → 0.694
			.andExpect(jsonPath(CARTER + ".usualX").value(0.861))
			.andExpect(jsonPath(CARTER + ".usualY").value(0.694))
			// 선발 grid가 없는 선수
			.andExpect(jsonPath(HOLT + ".usualX").isEmpty())
			.andExpect(jsonPath(HOLT + ".usualY").isEmpty());
	}

	@Test
	@Transactional
	void fewerThanThreeStartsIsNull() throws Exception {
		match(995001, 2026, "2026-09-20T14:00:00Z", "FINISHED");
		match(995002, 2026, "2026-09-27T14:00:00Z", "FINISHED");
		lineup(995001, 57, "actual", FOUR_FOUR_TWO, Map.of("3:1", slot(99009, null), "4:1", slot(99013, null)));
		lineup(995002, 57, "actual", FOUR_FOUR_TWO, Map.of("3:1", slot(99009, null), "4:1", slot(99013, null)));
		team57().andExpect(jsonPath(NOVAK + ".usualX").isEmpty())
			.andExpect(jsonPath(NOVAK + ".usualY").isEmpty())
			.andExpect(jsonPath(ADAMS + ".usualX").isEmpty());
	}

	@Test
	@Transactional
	void onlyThisTeamsFinishedActualLineupsOfThisSeasonCount() throws Exception {
		match(995001, 2026, "2026-09-20T14:00:00Z", "FINISHED");
		match(995002, 2026, "2026-09-27T14:00:00Z", "FINISHED");
		match(995003, 2026, "2026-10-04T14:00:00Z", "FINISHED");
		match(995004, 2025, "2026-03-01T15:00:00Z", "FINISHED"); // 지난 시즌
		match(995005, 2026, "2026-10-11T14:00:00Z", "TIMED"); // 아직 안 끝남
		for (int id : new int[] { 995001, 995002, 995003 }) {
			lineup(id, 57, "actual", FOUR_FOUR_TWO, Map.of("3:1", slot(99009, null)));
		}
		// Novak은 아스널 실제 선발 3경기라 왼쪽 미드(x .125). 같은 경기 상대 팀(58) 라인업에 같은 선수가 있어도,
		// 아스널 예상·공식 라인업, 지난 시즌·안 끝난 경기에 다른 자리가 있어도 섞이지 않는다
		lineup(995001, 58, "actual", FOUR_FOUR_TWO, Map.of("3:4", slot(99009, null), "4:2", slot(99013, 910013)));
		lineup(995002, 58, "actual", FOUR_FOUR_TWO, Map.of("3:4", slot(99009, null), "4:2", slot(99013, 910013)));
		lineup(995003, 58, "actual", FOUR_FOUR_TWO, Map.of("3:4", slot(99009, null), "4:2", slot(null, 910013)));
		lineup(995003, 57, "official", FOUR_FOUR_TWO, Map.of("3:4", slot(99009, null), "4:2", slot(99013, null)));
		lineup(995003, 57, "predicted", FOUR_FOUR_TWO, Map.of("3:4", slot(99009, null), "4:2", slot(99013, null)));
		lineup(995004, 57, "actual", FOUR_FOUR_TWO, Map.of("3:4", slot(99009, null), "4:2", slot(99013, null)));
		lineup(995005, 57, "actual", FOUR_FOUR_TWO, Map.of("3:4", slot(99009, null), "4:2", slot(99013, null)));
		team57().andExpect(jsonPath(NOVAK + ".usualX").value(0.125))
			.andExpect(jsonPath(NOVAK + ".usualY").value(0.667))
			// Adams는 아스널 실제 라인업에 없어(상대 팀·다른 종류·다른 경기에만) null
			.andExpect(jsonPath(ADAMS + ".usualX").isEmpty())
			.andExpect(jsonPath(ADAMS + ".usualY").isEmpty());
	}

	@Test
	@Transactional
	void slotHasExactlyTheOldFieldsPlusUsualXY() throws Exception {
		String body = team57().andReturn().getResponse().getContentAsString();
		JsonNode holt = JSON.readTree(body).get("startingXI").get("lines").get("gkp").get(0);
		JsonAssert.comparator(JsonCompareMode.STRICT).assertIsMatch("""
				{"id": 99001, "webName": "Holt", "position": "GKP", "status": "a", "starts": %d, "minutes": %d,
				 "nameKo": %s, "photoUrl": %s, "shirtNumber": %s, "usualX": null, "usualY": null}
				""".formatted(holt.get("starts").asInt(), holt.get("minutes").asInt(), holt.get("nameKo"),
				holt.get("photoUrl"), holt.get("shirtNumber")), holt.toString());
	}

	private void match(int id, int season, String kickoff, String status) {
		boolean finished = "FINISHED".equals(status);
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status,
				                     home_score, away_score)
				VALUES (?, ?, 5, ?::timestamptz, 57, 58, ?, ?, ?)
				""", id, season, kickoff, status, finished ? 1 : null, finished ? 0 : null);
	}

	/** rows = 행마다 인원(1행 = GK). owners에 없는 자리는 누구인지 모르는 슬롯 */
	private void lineup(int matchId, int teamId, String kind, int[] rows, Map<String, String> owners) {
		StringJoiner slots = new StringJoiner(", ", "[", "]");
		StringJoiner formation = new StringJoiner("-");
		for (int r = 0; r < rows.length; r++) {
			if (r > 0) {
				formation.add(String.valueOf(rows[r]));
			}
			for (int c = 1; c <= rows[r]; c++) {
				String grid = (r + 1) + ":" + c;
				String owner = owners.getOrDefault(grid, slot(null, null));
				slots.add("{" + owner + ", \"grid\": \"" + grid + "\"}");
			}
		}
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (?, ?, ?, ?, ?::jsonb, 'test')
				""", matchId, teamId, kind, formation.toString(), slots.toString());
	}

	private static String slot(Integer playerId, Integer apifootballId) {
		return "\"player_id\": " + playerId + ", \"apifootball_id\": " + apifootballId;
	}

}
