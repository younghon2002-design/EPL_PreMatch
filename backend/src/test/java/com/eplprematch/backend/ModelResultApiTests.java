package com.eplprematch.backend;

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
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

// 9-a 팀원 모델 결과 API (ListApiTests와 같은 컨텍스트·컨테이너). model_results 행은 테스트마다 넣고 되돌린다
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class ModelResultApiTests {

	private static final String ARS = """
			{"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "nameKo": "아스널",
			 "crestUrl": "https://crests.football-data.org/57.png"}""";

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private void insert(String kind, String modelVersion, String generatedAt, String payload) {
		jdbc.update("INSERT INTO model_results (kind, model_version, generated_at, payload, source_key) "
				+ "VALUES (?, ?, CAST(? AS timestamptz), CAST(? AS jsonb), 'raw/test')", kind, modelVersion, generatedAt,
				payload);
	}

	@Test
	void nothingLoadedIs404() throws Exception {
		for (String url : new String[] { "/api/ratings", "/api/simulation", "/api/predictions/performance" }) {
			mvc.perform(get(url)).andExpect(status().isNotFound())
				.andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON));
		}
		mvc.perform(get("/api/ratings")).andExpect(jsonPath("$.detail").value("No ratings result loaded yet"));
	}

	@Test
	@Transactional
	void theLatestResultIsPassedThroughWithItsTime() throws Exception {
		insert("ratings", "xg-poisson-v1", "2026-11-19T01:02:00Z",
				"{\"modelVersion\": \"xg-poisson-v1\", \"asOf\": \"old\", \"items\": []}");
		insert("ratings", "xg-poisson-v1", "2026-11-20T01:02:00Z", "{\"modelVersion\": \"xg-poisson-v1\", "
				+ "\"asOf\": \"2026-11-20T01:00:00Z\", \"items\": [{\"team\": " + ARS + ", \"att\": 1.651, "
				+ "\"trend\": [{\"date\": \"2026-11-20\", \"elo\": 1842}]}], \"model\": {\"maxGoals\": 10}}");
		mvc.perform(get("/api/ratings")).andExpect(status().isOk())
			.andExpect(jsonPath("$.asOf").value("2026-11-20T01:00:00Z"))
			.andExpect(jsonPath("$.modelVersion").value("xg-poisson-v1"))
			.andExpect(jsonPath("$.generatedAt").value("2026-11-20T01:02:00Z"))
			.andExpect(jsonPath("$.items[0].team.nameKo").value("아스널"))
			.andExpect(jsonPath("$.items[0].att").value(1.651))
			.andExpect(jsonPath("$.items[0].trend[0].elo").value(1842))
			.andExpect(jsonPath("$.model.maxGoals").value(10))
			.andExpect(jsonPath("$.basis").doesNotExist());
	}

	@Test
	@Transactional
	void performanceIsTheReplayAndAccuracyIsLive() throws Exception {
		insert("performance", "xg-poisson-v1", "2026-11-20T01:02:00Z", "{\"modelVersion\": \"xg-poisson-v1\", "
				+ "\"matchCount\": 100, \"rounds\": {\"11\": {\"matches\": [{\"fixtureId\": 1557461, \"matchId\": 990001}]}}}");
		insert("simulation", "xg-poisson-v1", "2026-11-20T01:02:00Z", "{\"modelVersion\": \"xg-poisson-v1\", "
				+ "\"afterRound\": 11, \"items\": [], \"keyMatch\": {\"fixtureId\": 1557472, \"matchId\": null, \"team\": "
				+ ARS + "}}");
		mvc.perform(get("/api/predictions/performance")).andExpect(status().isOk())
			.andExpect(jsonPath("$.basis").value("replay"))
			.andExpect(jsonPath("$.matchCount").value(100))
			.andExpect(jsonPath("$.rounds.11.matches[0].matchId").value(990001));
		mvc.perform(get("/api/simulation")).andExpect(status().isOk())
			.andExpect(jsonPath("$.afterRound").value(11))
			.andExpect(jsonPath("$.keyMatch.fixtureId").value(1557472))
			.andExpect(content().string(org.hamcrest.Matchers.containsString("\"matchId\":null")))
			.andExpect(jsonPath("$.basis").doesNotExist());
		mvc.perform(get("/api/predictions/accuracy")).andExpect(jsonPath("$.basis").value("live"));
		mvc.perform(get("/api/matches/990001")).andExpect(jsonPath("$.modelScore.basis").value("live"));
	}

	@Test
	@Transactional
	void theLatestAcrossModelVersionsIsShownBeforeTheSwitch() throws Exception {
		// 표시 모델(elo-baseline-v1)로 거르지 않는다: 팀원 결과는 전환 전에도 보인다
		insert("simulation", "xg-poisson-v1", "2026-11-20T01:02:00Z",
				"{\"modelVersion\": \"xg-poisson-v1\", \"afterRound\": 11, \"items\": []}");
		insert("simulation", "xg-poisson-v2", "2026-11-20T01:02:00Z",
				"{\"modelVersion\": \"xg-poisson-v2\", \"afterRound\": 11, \"items\": []}");
		mvc.perform(get("/api/simulation")).andExpect(jsonPath("$.modelVersion").value("xg-poisson-v1"));
	}

}
