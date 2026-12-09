package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.empty;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

import com.jayway.jsonpath.DocumentContext;
import com.jayway.jsonpath.JsonPath;

/**
 * 팀 시즌 기록 GET /api/teams/{id}/season-stats. 데이터는 team-season-seed.sql(시즌 2030, 손계산은 그 파일 주석). 시즌을 2030으로 둔
 * 컨텍스트라 dev-seed(2026)와 섞이지 않는다.
 */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused", "app.season=2030" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/team-season-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class TeamSeasonStatsApiTests {

	private static final int A = 57;

	private static final int B = 64;

	private static final int C = 65;

	private static final int D = 66;

	/** 경기가 없는 팀 */
	private static final int IDLE = 61;

	private static final Path CHECK_SQL = Path.of("..", "infra", "sql", "team-season-stats-check.sql");

	private static final List<String> METRICS = List.of("goalsFor", "goalsAgainst", "xg", "xga", "shots",
			"shotsOnTarget", "shotsAgainst", "possession", "passAccuracy", "corners", "fouls", "yellowCards",
			"redCards", "cleanSheets");

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(int team) throws Exception {
		return mvc.perform(get("/api/teams/" + team + "/season-stats"));
	}

	private DocumentContext json(String url) throws Exception {
		return JsonPath.parse(mvc.perform(get(url))
			.andExpect(status().isOk())
			.andReturn()
			.getResponse()
			.getContentAsString(StandardCharsets.UTF_8));
	}

	private static void metric(ResultActions r, String name, Number value, Number perMatch, Number leagueAvg,
			Integer rank, boolean lowerIsBetter, int matches) throws Exception {
		String p = "$.metrics." + name + ".";
		r.andExpect(jsonPath(p + "value").value(value))
			.andExpect(jsonPath(p + "perMatch").value(perMatch))
			.andExpect(jsonPath(p + "leagueAvg").value(leagueAvg))
			.andExpect(jsonPath(p + "rank").value(rank))
			.andExpect(jsonPath(p + "lowerIsBetter").value(lowerIsBetter))
			.andExpect(jsonPath(p + "matches").value(matches));
	}

	@Test
	void recordHomeAwayAndRecentComeFromScores() throws Exception {
		call(A).andExpect(status().isOk())
			.andExpect(jsonPath("$.team.id").value(A))
			.andExpect(jsonPath("$.team.tla").value("ARS"))
			// 리그 전체 대상 경기 중 마지막 킥오프 (점수 없는 995008·예정 995011은 대상이 아니다)
			.andExpect(jsonPath("$.asOf").value("2030-09-28T14:00:00Z"))
			// AWARDED 3-0(995005)은 들어가고, 점수 없는 FINISHED·TIMED·2029 시즌은 빠진다
			.andExpect(jsonPath("$.record.played").value(6))
			.andExpect(jsonPath("$.record.won").value(4))
			.andExpect(jsonPath("$.record.draw").value(2))
			.andExpect(jsonPath("$.record.lost").value(0))
			.andExpect(jsonPath("$.record.points").value(14))
			.andExpect(jsonPath("$.home.played").value(3))
			.andExpect(jsonPath("$.home.won").value(3))
			.andExpect(jsonPath("$.home.draw").value(0))
			.andExpect(jsonPath("$.home.lost").value(0))
			.andExpect(jsonPath("$.home.points").value(9))
			.andExpect(jsonPath("$.home.goalsFor").value(6))
			.andExpect(jsonPath("$.home.goalsAgainst").value(1))
			// 홈 3경기 중 통계가 있는 995001·995009만 (AWARDED 995005는 통계 없음)
			.andExpect(jsonPath("$.home.xg").value(3.9))
			.andExpect(jsonPath("$.home.xgMatches").value(2))
			.andExpect(jsonPath("$.away.played").value(3))
			.andExpect(jsonPath("$.away.won").value(1))
			.andExpect(jsonPath("$.away.draw").value(2))
			.andExpect(jsonPath("$.away.points").value(5))
			.andExpect(jsonPath("$.away.goalsFor").value(4))
			.andExpect(jsonPath("$.away.goalsAgainst").value(3))
			.andExpect(jsonPath("$.away.xg").value(2.65))
			.andExpect(jsonPath("$.away.xgMatches").value(2))
			// 최신순 5개 (995001은 6번째라 빠진다)
			.andExpect(jsonPath("$.recent[*].matchId", contains(995010, 995009, 995007, 995005, 995004)))
			.andExpect(jsonPath("$.recent[*].result", contains("W", "W", "D", "W", "D")))
			.andExpect(jsonPath("$.recent[*].venue", contains("AWAY", "HOME", "AWAY", "HOME", "AWAY")))
			.andExpect(jsonPath("$.recent[*].opponent.id", contains(B, D, C, C, D)))
			.andExpect(jsonPath("$.recent[0].goalsFor").value(1))
			.andExpect(jsonPath("$.recent[0].goalsAgainst").value(0))
			.andExpect(jsonPath("$.recent[0].kickoffAt").value("2030-09-28T14:00:00Z"))
			.andExpect(jsonPath("$.recent[0].opponent.nameKo").value("리버풀"));
	}

	@Test
	void metricsOfTeamA() throws Exception {
		ResultActions r = call(A).andExpect(status().isOk());
		metric(r, "goalsFor", 10, 1.67, 1.04, 1, false, 6);
		metric(r, "goalsAgainst", 4, 0.67, 1.17, 1, true, 6);
		metric(r, "xg", 6.55, 1.64, 1.27, 2, false, 4);
		metric(r, "xga", 3.7, 0.93, 1.31, 1, true, 4);
		metric(r, "shots", 56, 14.0, 11.08, 1, false, 4);
		metric(r, "shotsOnTarget", 22, 5.5, 4.04, 1, false, 4);
		metric(r, "shotsAgainst", 36, 9.0, 11.44, 1, true, 4);
		// 비율 항목은 value = perMatch = 시즌 %. passAccuracy는 원본 Passes %("99%")가 아니라 1810 / 2010
		metric(r, "possession", 58.0, 58.0, 49.5, 1, false, 4);
		metric(r, "passAccuracy", 90.0, 90.0, 85.4, 1, false, 4);
		metric(r, "corners", 23, 5.75, 4.58, 1, false, 4);
		metric(r, "fouls", 33, 8.25, 9.94, 1, true, 4);
		metric(r, "yellowCards", 4, 1.0, 1.58, 2, true, 4);
		metric(r, "redCards", 1, 0.25, 0.15, 3, true, 4);
		metric(r, "cleanSheets", 3, 0.5, 0.31, 1, false, 6);
	}

	@Test
	void equalValuesShareARankAndLowerIsBetterPutsSmallValuesFirst() throws Exception {
		// redCards(작을수록 위): B 0.00·C 0.00 공동 1위, A 0.25 3위, D 0.33 4위 → 1, 1, 3
		call(B).andExpect(jsonPath("$.metrics.redCards.value").value(0))
			.andExpect(jsonPath("$.metrics.redCards.perMatch").value(0.0))
			.andExpect(jsonPath("$.metrics.redCards.rank").value(1))
			.andExpect(jsonPath("$.metrics.goalsAgainst.rank").value(3))
			.andExpect(jsonPath("$.metrics.cleanSheets.rank").value(2))
			.andExpect(jsonPath("$.metrics.passAccuracy.value").value(84.4));
		call(C).andExpect(jsonPath("$.metrics.redCards.rank").value(1))
			.andExpect(jsonPath("$.metrics.goalsAgainst.rank").value(3))
			.andExpect(jsonPath("$.metrics.xg.rank").value(1));
		call(D).andExpect(jsonPath("$.metrics.redCards.rank").value(4))
			.andExpect(jsonPath("$.metrics.goalsAgainst.rank").value(2))
			.andExpect(jsonPath("$.metrics.cleanSheets.rank").value(2));
	}

	@Test
	void aMissingValueLeavesThatMatchOutOfThatItemOnly() throws Exception {
		// C: 995007 파울 null → 파울만 2경기. 카드 null은 0(995002·995003). AWARDED 995005는 득점에만 들어간다
		call(C).andExpect(jsonPath("$.metrics.fouls.value").value(17))
			.andExpect(jsonPath("$.metrics.fouls.perMatch").value(8.5))
			.andExpect(jsonPath("$.metrics.fouls.matches").value(2))
			.andExpect(jsonPath("$.metrics.shots.matches").value(3))
			.andExpect(jsonPath("$.metrics.yellowCards.value").value(1))
			.andExpect(jsonPath("$.metrics.yellowCards.matches").value(3))
			.andExpect(jsonPath("$.metrics.goalsFor.matches").value(4))
			.andExpect(jsonPath("$.metrics.xg.value").value(5.15))
			.andExpect(jsonPath("$.metrics.xg.perMatch").value(1.72));
	}

	@Test
	void aTeamWithoutMatchesHasNullsAndIsLeftOutOfTheLeague() throws Exception {
		call(IDLE).andExpect(status().isOk())
			.andExpect(jsonPath("$.team.id").value(IDLE))
			.andExpect(jsonPath("$.asOf").value("2030-09-28T14:00:00Z"))
			.andExpect(jsonPath("$.record.played").value(0))
			.andExpect(jsonPath("$.record.points").value(0))
			.andExpect(jsonPath("$.metrics.goalsFor.value").value(nullValue()))
			.andExpect(jsonPath("$.metrics.goalsFor.perMatch").value(nullValue()))
			.andExpect(jsonPath("$.metrics.goalsFor.rank").value(nullValue()))
			.andExpect(jsonPath("$.metrics.goalsFor.leagueAvg").value(1.04))
			.andExpect(jsonPath("$.metrics.goalsFor.matches").value(0))
			.andExpect(jsonPath("$.metrics.possession.value").value(nullValue()))
			.andExpect(jsonPath("$.home.played").value(0))
			.andExpect(jsonPath("$.home.xg").value(nullValue()))
			.andExpect(jsonPath("$.home.xgMatches").value(0))
			.andExpect(jsonPath("$.recent", empty()))
			.andExpect(jsonPath("$.rating.value").value(nullValue()))
			.andExpect(jsonPath("$.rating.ratedMatches").value(0))
			.andExpect(jsonPath("$.rating.leagueAvg").value(7.16))
			.andExpect(jsonPath("$.rating.rank").value(nullValue()))
			.andExpect(jsonPath("$.rating.top", empty()));
	}

	@Test
	void anUnknownTeamIs404() throws Exception {
		call(999).andExpect(status().isNotFound())
			.andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
			.andExpect(jsonPath("$.detail").value("Team 999 not found"));
	}

	@Test
	void teamRatingAveragesTheMatchAveragesAndRanksTheLeague() throws Exception {
		// 짝 없는 939001(6.00)은 들어가고, 더 옛 원본의 939002(1.00)·점수 없는 경기·2029 시즌 평점은 빠진다
		call(A).andExpect(jsonPath("$.rating.value").value(7.74))
			.andExpect(jsonPath("$.rating.ratedMatches").value(5))
			.andExpect(jsonPath("$.rating.leagueAvg").value(7.16))
			.andExpect(jsonPath("$.rating.rank").value(1));
		// 995006(평점 없음)은 분모에서 빠진다
		call(B).andExpect(jsonPath("$.rating.value").value(7.0))
			.andExpect(jsonPath("$.rating.ratedMatches").value(3))
			.andExpect(jsonPath("$.rating.rank").value(3))
			.andExpect(jsonPath("$.rating.top", empty()));
		call(C).andExpect(jsonPath("$.rating.value").value(7.33)).andExpect(jsonPath("$.rating.rank").value(2));
		call(D).andExpect(jsonPath("$.rating.value").value(6.57)).andExpect(jsonPath("$.rating.rank").value(4));
	}

	@Test
	void topThreeUseThePlayerPageAverage() throws Exception {
		// Delta는 이적 전 B 소속 경기(995003 9.00)도 들어가 7.80. Alpha·Bravo 7.25 동률은 이름순.
		// Charlie(4경기), Foxtrot(status u), 짝 없는 939001은 빠진다
		call(A).andExpect(jsonPath("$.rating.top[*].player.id", contains(99904, 99905, 99901)))
			.andExpect(jsonPath("$.rating.top[*].rating", contains(7.8, 7.4, 7.25)))
			.andExpect(jsonPath("$.rating.top[*].ratedMatches", contains(5, 5, 5)))
			.andExpect(jsonPath("$.rating.top[0].player.webName").value("Delta"))
			.andExpect(jsonPath("$.rating.top[0].player.nameKo").value("델타"))
			.andExpect(jsonPath("$.rating.top[0].player.position").value("MID"))
			.andExpect(jsonPath("$.rating.top[0].player.team.id").value(A))
			.andExpect(jsonPath("$.rating.top[0].player.photoUrl")
				.value("https://media.api-sports.io/football/players/930004.png"));

		DocumentContext team = json("/api/teams/" + A + "/season-stats");
		List<Map<String, Object>> top = team.read("$.rating.top");
		assertThat(top).hasSize(3);
		for (int i = 0; i < top.size(); i++) {
			int id = team.read("$.rating.top[" + i + "].player.id");
			DocumentContext page = json("/api/players/" + id);
			same(team.read("$.rating.top[" + i + "].rating"), page.read("$.seasonStats.averageRating"),
					"rating of " + id);
			same(team.read("$.rating.top[" + i + "].ratedMatches"), page.read("$.seasonStats.ratedMatches"),
					"ratedMatches of " + id);
		}
	}

	@Test
	void recordMatchesTheStandingsRows() throws Exception {
		DocumentContext standings = json("/api/standings");
		List<Map<String, Object>> rows = standings.read("$.items");
		assertThat(rows).hasSize(4);
		for (int i = 0; i < rows.size(); i++) {
			String row = "$.items[" + i + "].";
			int teamId = standings.read(row + "team.id");
			DocumentContext stats = json("/api/teams/" + teamId + "/season-stats");
			for (String field : List.of("played", "won", "draw", "lost", "points")) {
				same(stats.read("$.record." + field), standings.read(row + field), field + " of " + teamId);
			}
			same(stats.read("$.metrics.goalsFor.value"), standings.read(row + "goalsFor"), "goalsFor of " + teamId);
			same(stats.read("$.metrics.goalsAgainst.value"), standings.read(row + "goalsAgainst"),
					"goalsAgainst of " + teamId);
		}
	}

	/** 운영 확인 SQL(infra/sql/team-season-stats-check.sql)을 이 시드에 돌리면 네 팀 모두 API와 같은 숫자가 나온다 */
	@Test
	void theCheckSqlGivesTheSameNumbersAsTheApi() throws Exception {
		String file = Files.readString(CHECK_SQL, StandardCharsets.UTF_8);
		String body = file.substring(file.indexOf("BEGIN READ ONLY;") + "BEGIN READ ONLY;".length(),
				file.indexOf("ROLLBACK;"));
		body = body.strip();
		body = body.substring(0, body.length() - 1); // 끝의 ;
		String params = "2026::smallint AS season, 57 AS team_id";
		assertThat(body).contains(params);
		Map<Integer, Integer> unlinkedPlayers = Map.of(A, 1, B, 2, C, 2, D, 2);
		Map<Integer, Integer> unlinkedRows = Map.of(A, 1, B, 5, C, 5, D, 4);
		for (int teamId : List.of(A, B, C, D)) {
			List<Map<String, Object>> rows = jdbc
				.queryForList(body.replace(params, "2030::smallint AS season, " + teamId + " AS team_id"));
			DocumentContext api = json("/api/teams/" + teamId + "/season-stats");
			int metricRows = 0;
			for (Map<String, Object> row : rows) {
				String item = (String) row.get("item");
				String what = item + " of " + teamId;
				if (METRICS.contains(item)) {
					metricRows++;
					String p = "$.metrics." + item + ".";
					same(api.read(p + "value"), row.get("value"), what + " value");
					same(api.read(p + "perMatch"), row.get("per_match"), what + " perMatch");
					same(api.read(p + "rank"), row.get("rank"), what + " rank");
					same(api.read(p + "leagueAvg"), row.get("league_avg"), what + " leagueAvg");
					same(api.read(p + "matches"), row.get("matches"), what + " matches");
				}
				else if (item.equals("rating")) {
					same(api.read("$.rating.value"), row.get("value"), what + " value");
					same(api.read("$.rating.rank"), row.get("rank"), what + " rank");
					same(api.read("$.rating.leagueAvg"), row.get("league_avg"), what + " leagueAvg");
					same(api.read("$.rating.ratedMatches"), row.get("matches"), what);
				}
				else if (item.startsWith("record.")) {
					same(api.read("$." + item), row.get("value"), what);
					same(row.get("standings"), row.get("value"), what + " vs standings");
				}
				else {
					assertThat(item).isEqualTo("rating.unlinkedPlayers");
					same(unlinkedPlayers.get(teamId), row.get("value"), what);
					same(unlinkedRows.get(teamId), row.get("matches"), what + " rows");
				}
			}
			assertThat(metricRows).as("metric rows of " + teamId).isEqualTo(METRICS.size());
			assertThat(rows).as("rows of " + teamId).hasSize(METRICS.size() + 1 + 5 + 1);
		}
	}

	/** 숫자 비교 (JSON 숫자 표기·DB 형과 관계없이 값으로). 둘 다 null이어도 같다 */
	private static void same(Object actual, Object expected, String what) {
		if (expected == null) {
			assertThat(actual).as(what).isNull();
			return;
		}
		assertThat(actual).as(what).isNotNull();
		assertThat(new BigDecimal(actual.toString())).as(what).isEqualByComparingTo(new BigDecimal(expected.toString()));
	}

}
