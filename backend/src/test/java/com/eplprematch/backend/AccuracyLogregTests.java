package com.eplprematch.backend;

import static org.hamcrest.Matchers.closeTo;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;

// 화면 모델을 logreg-v1로 둔 경우 (별도 컨텍스트라 컨테이너도 따로 뜬다)
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused", "app.prediction.model-version=logreg-v1" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class AccuracyLogregTests {

	@Autowired
	private MockMvc mvc;

	@Test
	void accuracyComparesModelWithBaselineOnMatchesHavingBoth() throws Exception {
		// 대상: 킥오프 전 logreg·elo가 모두 있는 종료 경기 5개
		// (990013의 logreg와 990002의 두 행은 킥오프 뒤 계산이라 빠진다. 들어가면 6·7경기가 된다)
		// logreg 적중: 990001 H, 990003 A, 990004 H / 비적중: 990011(A 예측, 실제 H), 990012(A 예측, 실제 D)
		double model = -(Math.log(0.60) + Math.log(0.40) + Math.log(0.38) + Math.log(0.20) + Math.log(0.32)) / 5;
		double baseline = -(Math.log(0.55) + Math.log(0.27) + Math.log(0.50) + Math.log(0.62) + Math.log(0.28)) / 5;
		mvc.perform(get("/api/predictions/accuracy")).andExpect(status().isOk())
			.andExpect(jsonPath("$.modelVersion").value("logreg-v1"))
			.andExpect(jsonPath("$.baselineVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.accuracy.matchCount").value(5))
			.andExpect(jsonPath("$.accuracy.hits").value(3))
			.andExpect(jsonPath("$.accuracy.rate", closeTo(0.6, 1e-12)))
			.andExpect(jsonPath("$.logLoss.model", closeTo(model, 1e-12)))
			.andExpect(jsonPath("$.logLoss.baseline", closeTo(baseline, 1e-12)))
			.andExpect(jsonPath("$.logLoss.betterThanBaseline").value(false))
			// AI vs 팬: 990001(AI 적중·팬 적중), 990003(AI 적중·팬 비적중)
			.andExpect(jsonPath("$.vsFans.matchCount").value(2))
			.andExpect(jsonPath("$.vsFans.aiHits").value(2))
			.andExpect(jsonPath("$.vsFans.aiRate").value(1.0))
			.andExpect(jsonPath("$.vsFans.fanHits").value(1))
			.andExpect(jsonPath("$.vsFans.fanRate").value(0.5));
	}

	@Test
	void everyProbabilityUsesTheSameDisplayRule() throws Exception {
		// 990006(예정)은 elo 행만 있어 elo로 대신 표시, 990005는 logreg 행이 있어 logreg
		mvc.perform(get("/api/matches?team=57&matchday=11"))
			.andExpect(jsonPath("$.items[0].id").value(990006))
			.andExpect(jsonPath("$.items[0].prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.items[0].prediction.pHome").value(0.42));
		mvc.perform(get("/api/matches?team=397&matchday=11"))
			.andExpect(jsonPath("$.items[0].prediction.modelVersion").value("logreg-v1"))
			.andExpect(jsonPath("$.items[0].prediction.pHome").value(0.35));
		mvc.perform(get("/api/teams/57"))
			.andExpect(jsonPath("$.upcomingMatches[0].id").value(990006))
			.andExpect(jsonPath("$.upcomingMatches[0].prediction.modelVersion").value("elo-baseline-v1"));
		mvc.perform(get("/api/players/99013"))
			.andExpect(jsonPath("$.upcoming[0].id").value(990006))
			.andExpect(jsonPath("$.upcoming[0].prediction.modelVersion").value("elo-baseline-v1"));
		mvc.perform(get("/api/matches/990006"))
			.andExpect(jsonPath("$.match.prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.prediction").doesNotExist());
		mvc.perform(get("/api/matches/990001"))
			.andExpect(jsonPath("$.match.prediction.modelVersion").value("logreg-v1"))
			.andExpect(jsonPath("$.match.prediction.pHome").value(0.6))
			.andExpect(jsonPath("$.result.aiPick").value("HOME"))
			.andExpect(jsonPath("$.modelScore.modelVersion").value("logreg-v1"));
	}

	@Test
	void modelRowComputedAfterKickoffFallsBackToBaseline() throws Exception {
		// 990013의 logreg(AWAY 0.55)는 킥오프 뒤 계산이라 무효 → elo(AWAY 0.48)를 보여주고 elo로 판정
		mvc.perform(get("/api/matches/990013")).andExpect(status().isOk())
			.andExpect(jsonPath("$.match.prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.match.prediction.pAway").value(0.48))
			.andExpect(jsonPath("$.result.aiPick").value("AWAY"))
			.andExpect(jsonPath("$.result.aiHit").value(true));
		mvc.perform(get("/api/matches?team=397&matchday=8"))
			.andExpect(jsonPath("$.items[0].id").value(990013))
			.andExpect(jsonPath("$.items[0].prediction.modelVersion").value("elo-baseline-v1"));
	}

	@Test
	void bothRowsComputedAfterKickoffMeansNoPrediction() throws Exception {
		mvc.perform(get("/api/matches/990002")).andExpect(status().isOk())
			.andExpect(jsonPath("$.match.prediction").value(nullValue()))
			.andExpect(jsonPath("$.result.aiPick").value(nullValue()))
			.andExpect(jsonPath("$.result.aiHit").value(nullValue()))
			.andExpect(jsonPath("$.result.fanPick").value("DRAW"));
	}

}
