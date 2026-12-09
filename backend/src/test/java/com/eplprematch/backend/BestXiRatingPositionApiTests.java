package com.eplprematch.backend;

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
 * 베스트 11 선수의 rating·usualX·usualY (12-09). 데이터는 dev-seed.sql의 베스트 11(2026 시즌 9라운드 마감 10-24 10:00Z, 10라운드
 * 마감 10-31 10:00Z, 10라운드가 최신)과 평점(Adams 910013, Carter 910008)이고, 실제 라인업 grid는 테스트마다 넣고 되돌린다(시드의
 * 실제 라인업에는 grid가 없어 평소 자리에 들어가지 않는다). 10라운드 players[5] = Carter(99008), players[9] = Adams(99013)
 */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class BestXiRatingPositionApiTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final String ADAMS = "$.players[9]";

	private static final String CARTER = "$.players[5]";

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	@Test
	void ratingAveragesTheRoundMatchesThenRoundsHalfUp() throws Exception {
		// 10라운드가 최신: 마감(10-31 10:00) 뒤 matchday ≤ 10 경기 = 990001 + 연기됐다가 치른 990011(7R)·990012(8R)
		// Adams 8.10·8.90·6.55 → 7.85 → 7.9 (HALF_EVEN이면 7.8), Carter 7.65·평점 없음·7.20 → 7.425 → 7.4
		call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andExpect(jsonPath(ADAMS + ".id").value(99013))
			.andExpect(jsonPath(ADAMS + ".rating").value(7.9))
			.andExpect(jsonPath(CARTER + ".id").value(99008))
			.andExpect(jsonPath(CARTER + ".rating").value(7.4))
			// 짝(apifootball_id)이 없는 선수
			.andExpect(jsonPath("$.players[0].rating").isEmpty());
		call("/api/best-xi").andExpect(status().isOk()).andExpect(jsonPath("$.latest.players[9].rating").value(7.9));
	}

	@Test
	@Transactional
	void oneMatchWhenTheNextRoundIsStoredAndItsMatchesAreLeftOut() throws Exception {
		// 11라운드(마감 11-02 00:00)가 저장되면 10라운드 = [10-31 10:00, 11-02 00:00) → 990001 한 경기
		storeRound(11, "2026-11-02T00:00:00Z");
		// 9라운드 구간 [10-24 10:00, 10-31 10:00)의 경기 평점은 9라운드에만 들어간다
		match(995001, 9, "2026-10-25T14:00:00Z");
		jdbc.update("""
				INSERT INTO match_player_ratings (match_id, apifootball_player_id, team_id, apifootball_name, minutes,
				                                  rating, fetched_at)
				VALUES (995001, 910013, 57, 'Adams', 90, 5.00, now())
				""");
		call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andExpect(jsonPath(ADAMS + ".rating").value(8.1))
			// 7.65 → 7.7 (HALF_EVEN·내림이면 7.6)
			.andExpect(jsonPath(CARTER + ".rating").value(7.7));
		call("/api/best-xi/rounds/9").andExpect(status().isOk())
			.andExpect(jsonPath("$.players[9].id").value(99013))
			.andExpect(jsonPath("$.players[9].rating").value(5.0));
	}

	@Test
	@Transactional
	void onlyRatingsWithoutAValueIsNull() throws Exception {
		jdbc.update("UPDATE match_player_ratings SET rating = NULL WHERE apifootball_player_id = 910008");
		call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andExpect(jsonPath(CARTER + ".rating").isEmpty())
			.andExpect(jsonPath(ADAMS + ".rating").value(7.9));
	}

	@Test
	@Transactional
	void usualPositionIsTheSeasonAverageUpToThatRound() throws Exception {
		// 4-4-2. Adams 4:1(왼쪽 공격수 x .25, y 1), Carter 3:4(오른쪽 미드 x .875, y 2/3)
		match(995001, 5, "2026-09-20T14:00:00Z");
		match(995002, 6, "2026-09-27T14:00:00Z");
		match(995003, 10, "2026-11-01T19:00:00Z"); // 10라운드 경기 (9라운드 끝난 뒤)
		match(995004, 11, "2026-11-08T14:00:00Z"); // 11라운드: 10라운드 화면에 들어가면 안 된다
		lineup(995001, Map.of("4:1", slot(99013, 910013), "3:4", slot(99008, null)));
		lineup(995002, Map.of("4:1", slot(null, 910013), "3:4", slot(99008, 910008))); // Adams는 apifootball_id로만
		lineup(995003, Map.of("4:1", slot(99013, 910013), "3:4", slot(99008, null)));
		lineup(995004, Map.of("4:2", slot(99013, 910013), "3:1", slot(99008, null)));
		call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andExpect(jsonPath(ADAMS + ".usualX").value(0.25))
			.andExpect(jsonPath(ADAMS + ".usualY").value(1.0))
			.andExpect(jsonPath(CARTER + ".usualX").value(0.875))
			.andExpect(jsonPath(CARTER + ".usualY").value(0.667))
			// 선발 grid가 없는 선수(시드)
			.andExpect(jsonPath("$.players[0].usualX").isEmpty())
			.andExpect(jsonPath("$.players[0].usualY").isEmpty());
		// 9라운드(다음 라운드 10이 저장됨): 10라운드 마감 전 경기만 → 995001·995002 두 경기 → 3경기 미만이라 null
		call("/api/best-xi/rounds/9").andExpect(status().isOk())
			.andExpect(jsonPath("$.players[9].id").value(99013))
			.andExpect(jsonPath("$.players[9].usualX").isEmpty())
			.andExpect(jsonPath("$.players[9].usualY").isEmpty());
		// 11라운드가 저장돼도(마감 11-07 10:00) 그 뒤 경기 995004는 10라운드에 들어가지 않는다
		storeRound(11, "2026-11-07T10:00:00Z");
		call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andExpect(jsonPath(ADAMS + ".usualX").value(0.25))
			.andExpect(jsonPath(CARTER + ".usualX").value(0.875));
	}

	@Test
	@Transactional
	void pickHasExactlyTheOldFieldsPlusTheThreeNewOnes() throws Exception {
		match(995001, 5, "2026-09-20T14:00:00Z");
		match(995002, 6, "2026-09-27T14:00:00Z");
		match(995003, 7, "2026-10-04T14:00:00Z");
		lineup(995001, Map.of("4:1", slot(99013, 910013)));
		lineup(995002, Map.of("4:1", slot(null, 910013))); // 이 경기는 apifootball_id로만 찾는다
		lineup(995003, Map.of("4:1", slot(99013, 910013)));
		String body = call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andReturn()
			.getResponse()
			.getContentAsString();
		JsonNode adams = JSON.readTree(body).get("players").get(9);
		JsonAssert.comparator(JsonCompareMode.STRICT).assertIsMatch("""
				{"slot": 10, "points": 15, "id": 99013, "webName": "Adams", "nameKo": "애덤스", "position": "FWD",
				 "team": %s, "photoUrl": "https://media.api-sports.io/football/players/910013.png", "shirtNumber": 9,
				 "rating": 7.9, "usualX": 0.25, "usualY": 1.0}
				""".formatted(adams.get("team").toString()), adams.toString());
		// 평점·평소 자리가 없는 선수도 세 키가 null로 있다
		JsonNode keeper = JSON.readTree(body).get("players").get(0);
		JsonAssert.comparator(JsonCompareMode.LENIENT)
			.assertIsMatch("{\"rating\": null, \"usualX\": null, \"usualY\": null}", keeper.toString());
	}

	private void storeRound(int round, String deadline) {
		jdbc.update("""
				INSERT INTO best_xi_rounds (season, round, top_player_id, top_player_fpl_code, top_points, deadline_at,
				                            fetched_at, source_key)
				VALUES (2026, ?, 99013, 499013, 10, ?::timestamptz, now(), 'test')
				""", round, deadline);
	}

	private void match(int id, int matchday, String kickoff) {
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status,
				                     home_score, away_score)
				VALUES (?, 2026, ?, ?::timestamptz, 57, 58, 'FINISHED', 1, 0)
				""", id, matchday, kickoff);
	}

	/** 아스널(57) 4-4-2 실제 라인업. owners에 없는 자리는 누구인지 모르는 슬롯 */
	private void lineup(int matchId, Map<String, String> owners) {
		StringJoiner slots = new StringJoiner(", ", "[", "]");
		int[] rows = { 1, 4, 4, 2 };
		for (int r = 0; r < rows.length; r++) {
			for (int c = 1; c <= rows[r]; c++) {
				String grid = (r + 1) + ":" + c;
				String owner = owners.getOrDefault(grid, slot(null, null));
				slots.add("{" + owner + ", \"grid\": \"" + grid + "\"}");
			}
		}
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (?, 57, 'actual', '4-4-2', ?::jsonb, 'fpl-actual')
				""", matchId, slots.toString());
	}

	private static String slot(Integer playerId, Integer apifootballId) {
		return "\"player_id\": " + playerId + ", \"apifootball_id\": " + apifootballId;
	}

}
