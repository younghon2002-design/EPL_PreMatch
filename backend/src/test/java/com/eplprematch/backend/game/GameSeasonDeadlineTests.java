package com.eplprematch.backend.game;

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

/** 시즌 특별 예측 마감(app.game.season-deadline)이 지나면 409 (C1에는 없던 검사). 마감을 과거로 둔 별도 컨텍스트 */
@GameTest
@TestPropertySource(properties = "app.game.season-deadline=2020-01-01T00:00:00Z")
class GameSeasonDeadlineTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
		jdbc.update("""
				INSERT INTO model_results (kind, model_version, generated_at, payload, source_key) VALUES ('simulation',
				'xg-poisson-v1', now(), '{"items":[{"team":{"id":57},"title":0.40}]}', 'game-test')
				""");
	}

	@AfterEach
	void clean() {
		jdbc.update("DELETE FROM model_results WHERE source_key = 'game-test'");
	}

	@Test
	void afterTheDeadlineTheSeasonPickIsClosed() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "늦었다");
		mvc.perform(GameApi.as(get("/api/game"), a.cookie())).andExpect(jsonPath("$.seasonDeadline").value("2020-01-01T00:00:00Z"));
		mvc.perform(GameApi.as(put("/api/game/season-pick"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"teamId\":57,\"stake\":100}")).andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("season pick: closed"));
		// 400은 409보다 먼저
		mvc.perform(GameApi.as(put("/api/game/season-pick"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"teamId\":57,\"stake\":7}")).andExpect(status().isBadRequest());
		// 선택지 밖으로 밀려난 저장 팀(63): 같은 내용 재전송도 마감 뒤에는 409(선택지 안의 팀과 같다), 다른 내용은 400이 먼저
		jdbc.update("""
				INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, picked_at)
				SELECT profile_id, 2026, 63, '풀럼', 100, 50.00, now() FROM game_profiles
				""");
		mvc.perform(GameApi.as(put("/api/game/season-pick"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"teamId\":63,\"stake\":100}")).andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("season pick: closed"));
		mvc.perform(GameApi.as(put("/api/game/season-pick"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"teamId\":63,\"stake\":300}")).andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("teamId: invalid"));
	}

}
