package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.endsWith;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

// 2-2a 목록 조회 API 7개. 데이터는 src/test/resources/dev-seed.sql (로컬 확인과 같은 파일)
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class ListApiTests {

	private static final MediaType PROBLEM = MediaType.APPLICATION_PROBLEM_JSON;

	@Autowired
	private MockMvc mvc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	// 1) /api/teams

	@Test
	void teamsAreWrappedInItemsAndSortedByEnglishName() throws Exception {
		call("/api/teams").andExpect(status().isOk())
			.andExpect(jsonPath("$.items", hasSize(20)))
			.andExpect(jsonPath("$.items[0].name").value("AFC Bournemouth"))
			.andExpect(jsonPath("$.items[1].name").value("Arsenal FC"))
			.andExpect(jsonPath("$.items[1].nameKo").value("아스널"))
			.andExpect(jsonPath("$.items[1].crestUrl").value("https://crests.football-data.org/57.png"));
	}

	// 2) /api/teams/{id}

	@Test
	void teamDetailHasSquadByPositionUnavailableAndUpcoming() throws Exception {
		call("/api/teams/57").andExpect(status().isOk())
			.andExpect(jsonPath("$.team.tla").value("ARS"))
			.andExpect(jsonPath("$.squad.gkp", hasSize(2)))
			.andExpect(jsonPath("$.squad.def", hasSize(5)))
			.andExpect(jsonPath("$.squad.mid", hasSize(5)))
			.andExpect(jsonPath("$.squad.fwd", hasSize(3)))
			.andExpect(jsonPath("$.squad.fwd[*].webName", contains("Adams", "Ilic", "Mensah")))
			.andExpect(jsonPath("$.unavailable[*].webName", contains("Novak", "Moreau")))
			.andExpect(jsonPath("$.unavailable[1].newsAddedAt").value("2026-11-02T09:00:00Z"))
			.andExpect(jsonPath("$.upcomingMatches[*].id", contains(990006, 990009)))
			// 값이 없는 필드도 빼지 않고 null로 내려준다
			.andExpect(content().string(containsString("\"chanceOfPlayingNext\":null")));
	}

	@Test
	void unknownTeamIsProblemDetail404() throws Exception {
		call("/api/teams/999").andExpect(status().isNotFound())
			.andExpect(content().contentTypeCompatibleWith(PROBLEM))
			.andExpect(jsonPath("$.status").value(404))
			.andExpect(jsonPath("$.detail").value("Team 999 not found"));
	}

	// 3) /api/matches

	@Test
	void matchesAreSortedByKickoffWithUtcTimesAndNullPredictions() throws Exception {
		call("/api/matches").andExpect(status().isOk())
			// 2-2b 시드에서 현재 시즌 경기가 6개 늘었다 (10 → 16). 지난 시즌 맞대결 6경기는 시즌 필터로 빠진다
			.andExpect(jsonPath("$.items", hasSize(16)))
			.andExpect(jsonPath("$.items[0].id").value(990002))
			.andExpect(jsonPath("$.items[0].kickoffAt").value("2026-10-31T12:30:00Z"))
			.andExpect(jsonPath("$.items[0].home.nameKo").value("리버풀"))
			.andExpect(jsonPath("$.items[0].prediction").value(nullValue()))
			.andExpect(jsonPath("$.items[9].kickoffAt", endsWith("Z")))
			.andExpect(content().string(containsString("\"prediction\":null")));
	}

	@Test
	void matchesDateFilterUsesKstDayBoundaries() throws Exception {
		// 990001은 UTC 10-31 15:30 = KST 11-01 00:30, 990004는 UTC 11-01 16:30 = KST 11-02 01:30
		call("/api/matches?from=2026-11-01&to=2026-11-01").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].id", contains(990001, 990003)));
		call("/api/matches?from=2026-10-31&to=2026-10-31").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].id", contains(990002)));
	}

	@Test
	void matchesTeamAndMatchdayFilterAndConfiguredModelOnly() throws Exception {
		call("/api/matches?team=57&matchday=11").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].id", contains(990006)))
			.andExpect(jsonPath("$.items[0].prediction.pHome").value(0.42))
			.andExpect(jsonPath("$.items[0].prediction.predictedAt", endsWith("Z")))
			// 9-a: features가 없는 행은 필드를 빼지 않고 null
			.andExpect(jsonPath("$.items[0].prediction.features").value(nullValue()))
			.andExpect(content().string(containsString("\"features\":null")));
		// 990005에는 logreg-v1 행도 있지만 설정된 elo-baseline-v1 값만 보여야 한다
		call("/api/matches?team=397&matchday=11").andExpect(jsonPath("$.items[0].prediction.pHome").value(0.31))
			// 9-a: 그 행의 features(jsonb)를 그대로 (Elo 기준선 키 eloHome·eloAway·eloDiff)
			.andExpect(jsonPath("$.items[0].prediction.features.eloHome").value(1712.3))
			.andExpect(jsonPath("$.items[0].prediction.features.eloAway").value(1842.12))
			.andExpect(jsonPath("$.items[0].prediction.features.eloDiff").value(-1.2982))
			.andExpect(jsonPath("$.items[0].prediction.features.homeElo").doesNotExist())
			// C2: 보상 배수 = 1 ÷ (확률 × 1.05), 소수 둘째 자리 (0.31·0.26·0.43)
			.andExpect(content().string(containsString("\"multiplier\":{\"home\":3.07,\"draw\":3.66,\"away\":2.21}")));
		// 990004 pHome 0.50 → 1.90 (scale 2 그대로)
		call("/api/matches").andExpect(status().isOk())
			.andExpect(content().string(containsString("\"multiplier\":{\"home\":1.90,")));
	}

	@Test
	void badMatchParametersAre400() throws Exception {
		call("/api/matches?from=2026-13-01").andExpect(status().isBadRequest())
			.andExpect(content().contentTypeCompatibleWith(PROBLEM));
		call("/api/matches?from=2026-11-02&to=2026-11-01").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("from must not be after to"));
		call("/api/matches?team=abc").andExpect(status().isBadRequest());
	}

	// 4) /api/standings

	@Test
	void standingsAreOrderedByPosition() throws Exception {
		call("/api/standings").andExpect(status().isOk())
			.andExpect(jsonPath("$.items", hasSize(20)))
			.andExpect(jsonPath("$.items[0].position").value(1))
			.andExpect(jsonPath("$.items[0].team.id").value(57))
			.andExpect(jsonPath("$.items[0].points").value(25))
			.andExpect(jsonPath("$.items[0].goalDiff").value(14))
			.andExpect(jsonPath("$.items[0].updatedAt", endsWith("Z")))
			.andExpect(jsonPath("$.items[19].team.tla").value("HUL"));
	}

	// 5) /api/players

	@Test
	void playersByPointsBreakTiesByMinutesThenName() throws Exception {
		call("/api/players?sort=points&limit=3").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", contains("Adams", "Carter", "Baker")))
			.andExpect(jsonPath("$.items[*].points", contains(12, 12, 12)))
			// 2-2b: 공격포인트가 같으면 공동 순위 (표시 순서는 그대로)
			.andExpect(jsonPath("$.items[*].rank", contains(1, 1, 1)))
			.andExpect(jsonPath("$.items[1].goals").value(6))
			.andExpect(jsonPath("$.items[1].assists").value(6))
			.andExpect(jsonPath("$.items[2].team.nameKo").value("브라이턴"));
	}

	@Test
	void playerRankSkipsAfterTies() throws Exception {
		// 공격포인트 12, 12, 12, 11(Berg 860분), 11(Silva 880분) → 1, 1, 1, 4, 4
		call("/api/players?sort=points&limit=5").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", contains("Adams", "Carter", "Baker", "Berg", "Silva")))
			.andExpect(jsonPath("$.items[*].rank", contains(1, 1, 1, 4, 4)));
		// 득점 10, 9, 8(Baker 900분), 8(Berg 860분) → Berg가 앞, 1, 2, 3, 3
		call("/api/players?sort=goals&limit=4").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", contains("Adams", "Silva", "Berg", "Baker")))
			.andExpect(jsonPath("$.items[*].rank", contains(1, 2, 3, 3)));
	}

	@Test
	void playersDefaultSortIsGoals() throws Exception {
		call("/api/players").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[0].webName").value("Adams"))
			.andExpect(jsonPath("$.items[1].webName").value("Silva"));
	}

	@Test
	void badPlayerParametersAre400() throws Exception {
		call("/api/players?sort=xg").andExpect(status().isBadRequest())
			.andExpect(content().contentTypeCompatibleWith(PROBLEM));
		call("/api/players?limit=51").andExpect(status().isBadRequest());
		call("/api/players?limit=0").andExpect(status().isBadRequest());
	}

	// 6) /api/news

	@Test
	void newsIsNewestFirstWithTeamsAndNullTitleKo() throws Exception {
		call("/api/news").andExpect(status().isOk())
			.andExpect(jsonPath("$.items", hasSize(6)))
			.andExpect(jsonPath("$.items[0].title").value("Premier League power rankings: week 10"))
			.andExpect(jsonPath("$.items[0].teams", hasSize(0)))
			.andExpect(jsonPath("$.items[0].id").value(org.hamcrest.Matchers.matchesPattern("[0-9a-f]{64}")))
			.andExpect(jsonPath("$.page").value(0))
			.andExpect(jsonPath("$.size").value(20))
			.andExpect(jsonPath("$.hasNext").value(false))
			.andExpect(content().string(containsString("\"titleKo\":null")))
			// V10 썸네일: 있으면 주소, 없으면 null
			.andExpect(jsonPath("$.items[?(@.title == 'Moreau faces three weeks out')].thumbnailUrl")
				.value(contains("https://e0.365dm.com/dev/moreau-injury.jpg?20261102")))
			.andExpect(jsonPath("$.items[0].thumbnailUrl").value(nullValue()));
	}

	@Test
	void newsTeamFilterAndPaging() throws Exception {
		call("/api/news?team=57&size=2").andExpect(status().isOk())
			.andExpect(jsonPath("$.items", hasSize(2)))
			.andExpect(jsonPath("$.hasNext").value(true));
		call("/api/news?team=57&size=2&page=1").andExpect(status().isOk())
			.andExpect(jsonPath("$.items", hasSize(1)))
			.andExpect(jsonPath("$.items[0].teams[*].id", contains(57, 397)))
			.andExpect(jsonPath("$.hasNext").value(false));
		call("/api/news?size=51").andExpect(status().isBadRequest());
		call("/api/news?page=-1").andExpect(status().isBadRequest());
	}

	// 7) /api/meta/freshness

	@Test
	void freshnessListsLastSuccessPerSourceAndOldest() throws Exception {
		call("/api/meta/freshness").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].source",
					contains("collect-clubelo", "collect-football-data", "collect-fpl", "collect-match-stats",
							"collect-news")))
			// 성공한 적 없음: lastSuccessAt null, 마지막 실행은 failed
			.andExpect(jsonPath("$.items[0].lastSuccessAt").value(nullValue()))
			.andExpect(jsonPath("$.items[0].lastStatus").value("failed"))
			.andExpect(jsonPath("$.items[0].lastRunAt").value("2026-11-05T01:00:03Z"))
			.andExpect(jsonPath("$.items[1].lastSuccessAt").value("2026-11-05T00:00:11Z"))
			.andExpect(jsonPath("$.items[1].lastStatus").value("success"))
			// 마지막 실행이 실패해도 lastSuccessAt은 그 전 성공 시각
			.andExpect(jsonPath("$.items[2].lastSuccessAt").value("2026-11-04T23:00:30Z"))
			.andExpect(jsonPath("$.items[2].lastStatus").value("failed"))
			.andExpect(jsonPath("$.items[2].lastRunAt").value("2026-11-05T05:00:05Z"))
			// partial(V7)은 데이터가 들어간 실행이라 lastSuccessAt에 들어가고 상태는 그대로 보인다
			.andExpect(jsonPath("$.items[3].lastSuccessAt").value("2026-11-05T07:00:40Z"))
			.andExpect(jsonPath("$.items[3].lastStatus").value("partial"))
			.andExpect(jsonPath("$.items[3].lastRunAt").value("2026-11-05T07:00:40Z"))
			.andExpect(jsonPath("$.oldestSuccessAt").value("2026-11-04T23:00:30Z"))
			.andExpect(content().string(containsString("\"lastSuccessAt\":null")));
	}

	// /api 아래 없는 경로는 index.html이 아니라 404

	@Test
	void unknownApiPathIs404NotIndexHtml() throws Exception {
		call("/api/nope").andExpect(status().isNotFound()).andExpect(content().contentTypeCompatibleWith(PROBLEM));
		call("/api/teams/57/unknown").andExpect(status().isNotFound());
	}

}
