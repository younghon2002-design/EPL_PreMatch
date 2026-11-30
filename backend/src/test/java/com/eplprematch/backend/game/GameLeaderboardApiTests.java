package com.eplprematch.backend.game;

import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;


/** 예측 순이익 랭킹·모델 기준선 (C1 leaderboard의 server 모양) */
@GameTest
class GameLeaderboardApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	/** 랭킹에 넣을 프로필: 예측을 했고 순이익이 profit (50명 넘게 만들므로 API 대신 행을 바로 넣는다) */
	private void ranked(String nickname, int profit, String createdAt) {
		jdbc.update("""
				INSERT INTO game_profiles (nickname, nickname_key, agree_age, agree_terms, agree_alerts, recovery_hash, balance,
				                           profit, first_pick_at, created_at)
				VALUES (?, lower(?), true, true, false, sha256(convert_to(?, 'UTF8')), 1000, ?, now(), ?::timestamptz)
				""", nickname, nickname, nickname, profit, createdAt);
	}

	@Test
	void modelBaselineAloneWithTheSeedResults() throws Exception {
		// dev-seed 이번 시즌 끝난 경기(elo-baseline-v1 표시): 990001 +36, 990003 −50, 990004 +45, 990011 +27, 990012 −50,
		// 990013 +49 (990002는 인정되는 예측이 없어 빠진다) = +57
		mvc.perform(get("/api/game/leaderboard")).andExpect(status().isOk())
			.andExpect(jsonPath("$.scope").value("server"))
			.andExpect(jsonPath("$.participants").value(0))
			.andExpect(jsonPath("$.top", hasSize(0)))
			.andExpect(jsonPath("$.model.name").value("모델 (기준선)"))
			.andExpect(jsonPath("$.model.profit").value(57))
			.andExpect(jsonPath("$.model.stake").value(50))
			.andExpect(jsonPath("$.model.rank").value(1))
			.andExpect(jsonPath("$.me").value(nullValue()))
			.andExpect(jsonPath("$.aboveModel").value(0))
			.andExpect(jsonPath("$.meAboveModel").value(nullValue()));
	}

	@Test
	void sharedRanksTopFiftyAndTheModelAmongThem() throws Exception {
		ranked("일등", 300, "2026-11-01T00:00:00Z");
		ranked("공동둘째가", 100, "2026-11-02T00:00:00Z");
		ranked("공동둘째나", 100, "2026-11-01T12:00:00Z");
		ranked("모델아래", -20, "2026-11-03T00:00:00Z");
		for (int i = 0; i < 45; i++) {
			ranked("뒤" + i, -100 - i, "2026-11-04T00:00:00Z");
		}
		// 50위에 세 명이 같다: 같은 순위 50, 50번째 자리는 먼저 시작한 사람, 나머지 둘은 잘린다
		ranked("끝공동가", -200, "2026-11-06T00:00:00Z");
		ranked("끝공동나", -200, "2026-11-05T00:00:00Z");
		ranked("끝공동다", -200, "2026-11-07T00:00:00Z");
		// 예측을 안 한 사람과 k6 프로필은 랭킹 밖
		GameApi.Created idle = GameApi.create(mvc, "구경만");
		mvc.perform(post("/api/profile").contentType(MediaType.APPLICATION_JSON).content(GameApi.profileBody("k6-x-1"))
			.header("X-Load-Test", "k6").header("X-Forwarded-For", GameApi.nextIp()));
		jdbc.update("UPDATE game_profiles SET profit = 9999, first_pick_at = now() WHERE nickname = 'k6-x-1'");

		mvc.perform(GameApi.as(get("/api/game/leaderboard"), idle.cookie())).andExpect(status().isOk())
			.andExpect(jsonPath("$.participants").value(52))
			.andExpect(jsonPath("$.top", hasSize(50)))
			.andExpect(jsonPath("$.top[0].rank").value(1)).andExpect(jsonPath("$.top[0].name").value("일등"))
			.andExpect(jsonPath("$.top[0].profit").value(300))
			// 같은 순이익은 같은 순위, 먼저 시작한 사람이 앞
			.andExpect(jsonPath("$.top[1].rank").value(2)).andExpect(jsonPath("$.top[1].name").value("공동둘째나"))
			.andExpect(jsonPath("$.top[2].rank").value(2)).andExpect(jsonPath("$.top[2].name").value("공동둘째가"))
			.andExpect(jsonPath("$.top[3].rank").value(4))
			.andExpect(jsonPath("$.top[48].rank").value(49)).andExpect(jsonPath("$.top[48].name").value("뒤44"))
			.andExpect(jsonPath("$.top[49].rank").value(50)).andExpect(jsonPath("$.top[49].name").value("끝공동나"))
			.andExpect(jsonPath("$.top[49].profit").value(-200))
			.andExpect(jsonPath("$.top[*].name", not(hasItem("끝공동가"))))
			.andExpect(jsonPath("$.top[*].name", not(hasItem("끝공동다"))))
			// 모델 +57: 위에 3명
			.andExpect(jsonPath("$.model.rank").value(4))
			.andExpect(jsonPath("$.aboveModel").value(3))
			// 예측을 안 한 나: 이름·순이익 0, 순위 없음
			.andExpect(jsonPath("$.me.name").value("구경만"))
			.andExpect(jsonPath("$.me.profit").value(0))
			.andExpect(jsonPath("$.me.rank").value(nullValue()))
			.andExpect(jsonPath("$.meAboveModel").value(false));
	}

	@Test
	void myRankAmongParticipants() throws Exception {
		ranked("앞사람", 200, "2026-11-01T00:00:00Z");
		GameApi.Created me = GameApi.create(mvc, "나야");
		jdbc.update("UPDATE game_profiles SET profit = 120, first_pick_at = now() WHERE nickname = '나야'");
		mvc.perform(GameApi.as(get("/api/game/leaderboard"), me.cookie()))
			.andExpect(jsonPath("$.me.rank").value(2))
			.andExpect(jsonPath("$.me.profit").value(120))
			.andExpect(jsonPath("$.meAboveModel").value(true));
	}

}
