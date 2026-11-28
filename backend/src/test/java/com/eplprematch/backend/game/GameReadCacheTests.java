package com.eplprematch.backend.game;

import static org.hamcrest.Matchers.contains;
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
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

/**
 * 게임 읽기의 서버별 캐시 (리뷰 ⑬, GameReadCache): 시즌 경기 요약은 캐시 동안 그대로, 내 예측·잔액은 늘 지금 값. 캐시를 켠 별도
 * 컨텍스트(다른 게임 테스트는 cache-ttl 0)
 */
@GameTest
@TestPropertySource(properties = "app.game.cache-ttl=1h")
class GameReadCacheTests {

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
		jdbc.update("UPDATE matches SET status = 'TIMED' WHERE match_id = 990006");
		GameApi.reset(jdbc);
	}

	@Test
	void theGameCachesTheSeasonButNeverMyPicksOrBalance() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "캐시확인");
		mvc.perform(GameApi.as(get("/api/game"), a.cookie()))
			.andExpect(jsonPath("$.round.matches[?(@.id == 990006)].status").value(contains("TIMED")))
			.andExpect(jsonPath("$.balance").value(1000));
		jdbc.update("UPDATE matches SET status = 'POSTPONED' WHERE match_id = 990006");
		// 저장은 캐시를 쓰지 않는다: 연기된 990006은 바로 마감, 990005는 저장
		mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":{\"990006\":{\"choice\":\"HOME\",\"stake\":50}}}")).andExpect(status().isConflict());
		mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}}")).andExpect(status().isOk());
		// 다음 읽기: 경기 요약은 캐시라 아직 TIMED, 내 예측·잔액·참여자 수는 지금 값
		mvc.perform(GameApi.as(get("/api/game"), a.cookie()))
			.andExpect(jsonPath("$.round.matches[?(@.id == 990006)].status").value(contains("TIMED")))
			.andExpect(jsonPath("$.myPicks.990005.stake").value(100)).andExpect(jsonPath("$.balance").value(900))
			.andExpect(jsonPath("$.participants").value(1));
	}

}
