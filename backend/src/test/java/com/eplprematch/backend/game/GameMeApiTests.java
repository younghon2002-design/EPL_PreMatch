package com.eplprematch.backend.game;

import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;

/** 내 예측 게임 기록 GET /api/game/me (C1과 같은 모양) */
@GameTest
class GameMeApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	@AfterEach
	void restoreSeed() {
		jdbc.update("UPDATE matches SET status = 'TIMED', home_score = NULL, away_score = NULL WHERE match_id = 990005");
		GameApi.reset(jdbc);
	}

	@Test
	void needsAProfile() throws Exception {
		mvc.perform(get("/api/game/me")).andExpect(status().isUnauthorized())
			.andExpect(jsonPath("$.detail").value("profile required"));
	}

	@Test
	void myPredictionsNewestKickoffFirstWithWhatAHitWouldPay() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "내기록");
		mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":{\"990005\":{\"choice\":\"HOME\",\"stake\":100},\"990006\":{\"choice\":\"DRAW\",\"stake\":50}}}"))
			.andExpect(status().isOk());
		mvc.perform(GameApi.as(get("/api/game/me"), a.cookie())).andExpect(status().isOk())
			.andExpect(jsonPath("$.user.nickname").value("내기록"))
			.andExpect(jsonPath("$.balance").value(850))
			.andExpect(jsonPath("$.profit").value(0))
			.andExpect(jsonPath("$.rank").value(1))
			.andExpect(jsonPath("$.participants").value(1))
			.andExpect(jsonPath("$.modelProfit").value(57))
			.andExpect(jsonPath("$.picks", hasSize(2)))
			.andExpect(jsonPath("$.picks[0].match.id").value(990006))
			.andExpect(jsonPath("$.picks[0].match.home.nameKo").value("맨체스터 시티"))
			.andExpect(jsonPath("$.picks[0].match.prediction.pDraw").value(0.27))
			.andExpect(jsonPath("$.picks[0].choice").value("DRAW"))
			.andExpect(jsonPath("$.picks[0].stake").value(50))
			.andExpect(jsonPath("$.picks[0].multiplier").value(3.53))
			.andExpect(jsonPath("$.picks[0].status").value("pending"))
			.andExpect(jsonPath("$.picks[0].payout").value(176))
			.andExpect(jsonPath("$.picks[1].match.id").value(990005))
			.andExpect(jsonPath("$.picks[1].payout").value(307))
			.andExpect(jsonPath("$.seasonPick").value(nullValue()));
		// 빗나가도 payout은 '맞혔다면 받는 포인트' 그대로 (C1)
		jdbc.update("UPDATE matches SET status = 'FINISHED', home_score = 0, away_score = 2 WHERE match_id = 990005");
		mvc.perform(GameApi.as(get("/api/game/me"), a.cookie())).andExpect(jsonPath("$.picks[1].status").value("lost"))
			.andExpect(jsonPath("$.picks[1].payout").value(307))
			.andExpect(jsonPath("$.profit").value(-100))
			.andExpect(jsonPath("$.balance").value(850));
	}

}
