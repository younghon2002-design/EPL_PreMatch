package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.matchesPattern;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

/** 지갑·출석·주간 기본 지급·알림 설정 (C2, C1과 같은 모양) */
@GameTest
class GameWalletApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	private int balance() {
		return jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class);
	}

	private int ledgerSum() {
		return jdbc.queryForObject("SELECT coalesce(sum(delta), 0) FROM game_ledger", Integer.class);
	}

	/** 같은 요청을 동시에 n번 → 상태 코드들 */
	private List<Integer> concurrently(int n, MockHttpServletRequestBuilder request) throws Exception {
		ExecutorService pool = Executors.newFixedThreadPool(n);
		CountDownLatch start = new CountDownLatch(1);
		List<Future<Integer>> results = new ArrayList<>();
		for (int i = 0; i < n; i++) {
			results.add(pool.submit(() -> {
				start.await();
				return mvc.perform(request).andReturn().getResponse().getStatus();
			}));
		}
		start.countDown();
		List<Integer> statuses = new ArrayList<>();
		for (Future<Integer> f : results) {
			statuses.add(f.get());
		}
		pool.shutdown();
		return statuses;
	}

	@Test
	void aNewWalletHasTheStartBonusAsItsOnlyLine() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "지갑");
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(1000))
			.andExpect(jsonPath("$.inPlay").value(0))
			.andExpect(jsonPath("$.potential").value(0))
			.andExpect(jsonPath("$.profit").value(0))
			.andExpect(jsonPath("$.checkedInToday").value(false))
			.andExpect(jsonPath("$.history", hasSize(1)))
			.andExpect(jsonPath("$.history[0].at", matchesPattern(".*Z$")))
			.andExpect(jsonPath("$.history[0].type").value("join"))
			.andExpect(jsonPath("$.history[0].text").value("시작 보상"))
			.andExpect(jsonPath("$.history[0].delta").value(1000))
			.andExpect(jsonPath("$.history[0].balance").value(1000));
	}

	@Test
	void checkInOnceADay() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "출석");
		mvc.perform(GameApi.as(post("/api/me/check-in"), a.cookie())).andExpect(status().isOk())
			.andExpect(content().json("{\"balance\":1050}"));
		mvc.perform(GameApi.as(post("/api/me/check-in"), a.cookie())).andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("check-in: already today"));
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.checkedInToday").value(true))
			.andExpect(jsonPath("$.history[0].type").value("checkin"))
			.andExpect(jsonPath("$.history[0].text").value("출석 보상"))
			.andExpect(jsonPath("$.history[0].delta").value(50))
			.andExpect(jsonPath("$.history[0].balance").value(1050));
	}

	@Test
	void tenCheckInsAtOnceCountOnce() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "동시출석");
		List<Integer> statuses = concurrently(10, post("/api/me/check-in").cookie(a.cookie()));
		assertThat(statuses).containsOnly(200, 409);
		assertThat(statuses.stream().filter((s) -> s == 200).count()).isEqualTo(1);
		assertThat(balance()).isEqualTo(1050).isEqualTo(ledgerSum());
	}

	@Test
	void weeklyRefillBelowTheSmallestStakeWithNothingPendingOncePerWeek() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "빈지갑");
		jdbc.update("UPDATE game_profiles SET balance = 49");
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.balance").value(349))
			.andExpect(jsonPath("$.history[0].type").value("refill"))
			.andExpect(jsonPath("$.history[0].text").value("주간 기본 지급 (0P 회복)"))
			.andExpect(jsonPath("$.history[0].delta").value(300));
		jdbc.update("UPDATE game_profiles SET balance = 0");
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.balance").value(0));
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE type = 'refill'", Integer.class)).isOne();
	}

	@Test
	void noRefillWhileAMatchPredictionIsPending() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "대기중");
		jdbc.update("UPDATE game_profiles SET balance = 0");
		jdbc.update("""
				INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, picked_at)
				SELECT profile_id, 990005, 'HOME', 500, 3.07, now() FROM game_profiles
				""");
		mvc.perform(GameApi.as(get("/api/profile"), a.cookie())).andExpect(status().isOk());
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.balance").value(0))
			.andExpect(jsonPath("$.inPlay").value(500))
			.andExpect(jsonPath("$.potential").value(1535));
	}

	@Test
	void aWriteWithAPendingPredictionDoesNotRefillEither() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "쓰기대기");
		for (int id : new int[] { 990005, 990006 }) {
			mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
				.content("{\"picks\":{\"" + id + "\":{\"choice\":\"HOME\",\"stake\":500}}}")).andExpect(status().isOk());
		}
		mvc.perform(GameApi.as(post("/api/me/check-in"), a.cookie())).andExpect(content().json("{\"balance\":50}"));
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE type = 'refill'", Integer.class)).isZero();
	}

	@Test
	void manyReadsAtOnceRefillOnce() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "동시지급");
		jdbc.update("UPDATE game_profiles SET balance = 0");
		assertThat(concurrently(10, get("/api/me/wallet").cookie(a.cookie()))).containsOnly(200);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE type = 'refill'", Integer.class)).isOne();
		assertThat(balance()).isEqualTo(300);
	}

	@Test
	void everythingHereNeedsAProfile() throws Exception {
		mvc.perform(get("/api/me/wallet")).andExpect(status().isUnauthorized())
			.andExpect(jsonPath("$.detail").value("profile required"));
		mvc.perform(post("/api/me/check-in")).andExpect(status().isUnauthorized());
		mvc.perform(get("/api/me/alerts")).andExpect(status().isUnauthorized());
		mvc.perform(put("/api/me/alerts").contentType(MediaType.APPLICATION_JSON).content("{}"))
			.andExpect(status().isUnauthorized());
		mvc.perform(post("/api/me/check-in").header("Origin", "http://evil.example")).andExpect(status().isForbidden());
	}

	@Test
	void alertSettingsAreStoredOnly() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "알림");
		mvc.perform(GameApi.as(get("/api/me/alerts"), a.cookie())).andExpect(status().isOk()).andExpect(content().json(
				"{\"teamIds\":[],\"lineup\":true,\"bigChange\":true,\"result\":false,\"gameDeadline\":true}", JsonCompareMode.STRICT));
		String body = "{\"teamIds\":[57,61,57],\"lineup\":false,\"bigChange\":true,\"result\":true,\"gameDeadline\":false,\"x\":1}";
		mvc.perform(GameApi.as(put("/api/me/alerts"), a.cookie()).contentType(MediaType.APPLICATION_JSON).content(body))
			.andExpect(status().isOk()).andExpect(content().json(
					"{\"teamIds\":[57,61],\"lineup\":false,\"bigChange\":true,\"result\":true,\"gameDeadline\":false}", JsonCompareMode.STRICT));
		mvc.perform(GameApi.as(get("/api/me/alerts"), a.cookie())).andExpect(jsonPath("$.teamIds[1]").value(61))
			.andExpect(jsonPath("$.lineup").value(false));
		for (String bad : List.of("{\"teamIds\":[999],\"lineup\":true,\"bigChange\":true,\"result\":true,\"gameDeadline\":true}",
				"{\"teamIds\":[57],\"lineup\":true}", "{\"teamIds\":\"57\",\"lineup\":true,\"bigChange\":true,\"result\":true,\"gameDeadline\":true}",
				"[]")) {
			mvc.perform(GameApi.as(put("/api/me/alerts"), a.cookie()).contentType(MediaType.APPLICATION_JSON).content(bad))
				.andExpect(status().isBadRequest());
		}
	}

	@Test
	void alertDefaultsFollowTheTeamPickedAtSignup() throws Exception {
		String token = GameApi.token(mvc.perform(post("/api/profile").contentType(MediaType.APPLICATION_JSON)
			.content("{\"nickname\":\"응원팀\",\"teamId\":57,\"agreements\":{\"age\":true,\"terms\":true}}")
			.header("X-Forwarded-For", GameApi.nextIp())).andExpect(status().isOk()).andReturn());
		mvc.perform(GameApi.as(get("/api/me/alerts"), new jakarta.servlet.http.Cookie(GameCookie.NAME, token)))
			.andExpect(jsonPath("$.teamIds[0]").value(57)).andExpect(jsonPath("$.teamIds", hasSize(1)));
	}

}
