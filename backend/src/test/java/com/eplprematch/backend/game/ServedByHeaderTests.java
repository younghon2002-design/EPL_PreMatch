package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.web.servlet.MockMvc;

/** /api 응답의 X-Served-By (서버 이름 해시 8자, 서버마다 같은 값). 정적 파일·actuator에는 붙이지 않는다 */
@GameTest
class ServedByHeaderTests {

	@Autowired
	private MockMvc mvc;

	@Test
	void apiResponsesSayWhichServerAnswered() throws Exception {
		String first = mvc.perform(get("/api/game/leaderboard")).andReturn().getResponse().getHeader("X-Served-By");
		String second = mvc.perform(get("/api/profile")).andReturn().getResponse().getHeader("X-Served-By");
		assertThat(first).matches("[0-9a-f]{8}").isEqualTo(second);
		assertThat(mvc.perform(get("/actuator/health")).andReturn().getResponse().getHeader("X-Served-By")).isNull();
	}

}
