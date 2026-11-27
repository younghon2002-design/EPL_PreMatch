package com.eplprematch.backend;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;

// 9-a 표시 모델 전환: PREDICTION_MODEL_VERSION=xg-poisson-v1 (별도 컨텍스트라 컨테이너도 따로 뜬다)
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused", "app.prediction.model-version=xg-poisson-v1" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class ModelSwitchApiTests {

	@Autowired
	private MockMvc mvc;

	@Test
	void matchesShowTheTeammateModelAndFallBackToTheBaseline() throws Exception {
		// 990005에는 xg-poisson-v1 행이 있어 그것을, 990006은 기준선 행만 있어 기준선을 보인다
		mvc.perform(get("/api/matches?team=397&matchday=11")).andExpect(status().isOk())
			.andExpect(jsonPath("$.items[0].id").value(990005))
			.andExpect(jsonPath("$.items[0].prediction.modelVersion").value("xg-poisson-v1"))
			.andExpect(jsonPath("$.items[0].prediction.pHome").value(0.28))
			.andExpect(jsonPath("$.items[0].prediction.features.xgHome").value(1.12))
			.andExpect(jsonPath("$.items[0].prediction.features.likelyScore").value("1-1"))
			.andExpect(jsonPath("$.items[0].prediction.features.eloAway").value(1780.5))
			// C2: 배수도 보이는 모델의 확률로 (0.28·0.24·0.48)
			.andExpect(content().string(containsString("\"multiplier\":{\"home\":3.40,\"draw\":3.97,\"away\":1.98}")));
		mvc.perform(get("/api/matches?team=57&matchday=11"))
			.andExpect(jsonPath("$.items[0].prediction.modelVersion").value("elo-baseline-v1"));
	}

	@Test
	void historyFollowsTheShownModel() throws Exception {
		// xg 이력 3행(2일 전·1일 전 같은 값, 30분 전)에서 1일 전이 접힌다. 마지막 기록 = 화면 확률
		mvc.perform(get("/api/matches/990005")).andExpect(status().isOk())
			.andExpect(jsonPath("$.match.prediction.modelVersion").value("xg-poisson-v1"))
			.andExpect(jsonPath("$.predictionHistory", hasSize(2)))
			.andExpect(jsonPath("$.predictionHistory[0].pHome").value(0.30))
			.andExpect(jsonPath("$.predictionHistory[0].reason").value("FIRST"))
			.andExpect(jsonPath("$.predictionHistory[1].pHome").value(0.28))
			.andExpect(jsonPath("$.predictionHistory[1].pAway").value(0.48))
			.andExpect(jsonPath("$.predictionHistory[1].reason").value("UPDATE"));
		// 설정 모델 행이 없어 기준선이 보이면 기록도 기준선 이력
		mvc.perform(get("/api/matches/990006"))
			.andExpect(jsonPath("$.match.prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.predictionHistory", hasSize(1)))
			.andExpect(jsonPath("$.predictionHistory[0].pHome").value(0.42));
	}

}
