package com.eplprematch.backend.game;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;

import jakarta.servlet.http.Cookie;

import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 게임 테스트 도우미: 프로필 만들기(쿠키 받기), 쿠키 읽기, 게임 테이블 비우기 */
final class GameApi {

	static final JsonMapper JSON = JsonMapper.builder().build();

	private static final AtomicInteger IP = new AtomicInteger(1);

	private GameApi() {
	}

	/** 테스트마다 다른 IP (IP당 제한이 테스트끼리 섞이지 않게) */
	static String nextIp() {
		int n = IP.getAndIncrement();
		return "198.51." + (n / 250) + "." + (n % 250 + 1);
	}

	static void reset(JdbcTemplate jdbc) {
		jdbc.execute("TRUNCATE game_profiles CASCADE");
	}

	record Created(Cookie cookie, String token, String recoveryCode, JsonNode body) {
	}

	static String profileBody(String nickname) {
		return "{\"nickname\":\"" + nickname + "\",\"teamId\":null,\"agreements\":{\"age\":true,\"terms\":true,\"alerts\":false}}";
	}

	static Created create(MockMvc mvc, String nickname) throws Exception {
		MvcResult r = mvc.perform(post("/api/profile").contentType(MediaType.APPLICATION_JSON).content(profileBody(nickname))
			.header("X-Forwarded-For", nextIp())).andExpect(status().isOk()).andReturn();
		String token = token(r);
		JsonNode body = JSON.readTree(r.getResponse().getContentAsString());
		return new Created(new Cookie(GameCookie.NAME, token), token, body.get("recoveryCode").asString(), body);
	}

	/** 응답의 Set-Cookie epl_game 값 (지우는 쿠키면 "") */
	static String token(MvcResult r) {
		List<String> headers = r.getResponse().getHeaders("Set-Cookie");
		for (String h : headers) {
			if (h.startsWith(GameCookie.NAME + "=")) {
				return h.substring(GameCookie.NAME.length() + 1, h.indexOf(';'));
			}
		}
		return null;
	}

	static MockHttpServletRequestBuilder as(MockHttpServletRequestBuilder b, Cookie cookie) {
		return b.cookie(cookie).header("X-Forwarded-For", nextIp());
	}

	static JsonNode json(MvcResult r) throws Exception {
		return JSON.readTree(r.getResponse().getContentAsString());
	}

	/** 모두 같은 순간에 시작해 결과를 순서대로 (스레드마다 풀의 다른 DB 커넥션 = 서버 여러 대와 같은 상황) */
	static <T> List<T> concurrently(List<Callable<T>> tasks) throws Exception {
		ExecutorService pool = Executors.newFixedThreadPool(tasks.size());
		CountDownLatch start = new CountDownLatch(1);
		List<Future<T>> futures = new ArrayList<>();
		for (Callable<T> task : tasks) {
			futures.add(pool.submit(() -> {
				start.await();
				return task.call();
			}));
		}
		start.countDown();
		List<T> out = new ArrayList<>();
		for (Future<T> f : futures) {
			out.add(f.get());
		}
		pool.shutdown();
		return out;
	}

	/**
	 * 테스트용 포인트 더하기: 잔액과 거래 내역 한 줄(refill '테스트 지급', 유일 키 test:…)을 같이 (잔액 = 내역 합이 그대로).
	 * 12-09 치장 가격이 시작 보상 1,000P보다 비싸져 상점 테스트가 쓴다
	 */
	static void topUp(JdbcTemplate jdbc, String nickname, int amount) {
		jdbc.update("""
				WITH p AS (UPDATE game_profiles SET balance = balance + ? WHERE nickname = ? RETURNING profile_id, balance)
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				SELECT profile_id, now(), 'refill', '테스트 지급', ?, balance, 'test:' || md5(random()::text) FROM p
				""", amount, nickname, amount);
	}

	/** 잔액 = 거래 내역 delta 합 = 마지막 balance_after (프로필마다) */
	static void assertLedgerMatchesBalance(JdbcTemplate jdbc) {
		List<String> broken = jdbc.queryForList("""
				SELECT p.nickname FROM game_profiles p
				WHERE p.balance <> (SELECT coalesce(sum(delta), 0) FROM game_ledger l WHERE l.profile_id = p.profile_id)
				   OR p.balance <> (SELECT balance_after FROM game_ledger l WHERE l.profile_id = p.profile_id
				                    ORDER BY entry_id DESC LIMIT 1)
				""", String.class);
		org.assertj.core.api.Assertions.assertThat(broken).as("balance = ledger sum = last balance_after").isEmpty();
	}

}
