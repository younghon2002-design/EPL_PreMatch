package com.eplprematch.backend;

import static org.hamcrest.Matchers.closeTo;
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
		// 대상: logreg·elo가 모두 있는 종료 경기 5개 (990013은 logreg 없음, 990002는 둘 다 없음)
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
	void matchDetailFallsBackToBaselineWhenModelRowIsMissing() throws Exception {
		mvc.perform(get("/api/matches/990001")).andExpect(status().isOk())
			.andExpect(jsonPath("$.prediction.modelVersion").value("logreg-v1"))
			.andExpect(jsonPath("$.prediction.pHome").value(0.6))
			.andExpect(jsonPath("$.match.prediction.pHome").value(0.6))
			.andExpect(jsonPath("$.modelScore.modelVersion").value("logreg-v1"));
		// 990013에는 logreg가 없어 기준선을 보여준다. 경기 요약(match.prediction)은 목록과 같이 설정 모델만이라 null
		mvc.perform(get("/api/matches/990013")).andExpect(status().isOk())
			.andExpect(jsonPath("$.prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.prediction.pAway").value(0.48))
			.andExpect(jsonPath("$.match.prediction").value(org.hamcrest.Matchers.nullValue()))
			.andExpect(jsonPath("$.result.aiPick").value("AWAY"))
			.andExpect(jsonPath("$.result.aiHit").value(true));
	}

}
