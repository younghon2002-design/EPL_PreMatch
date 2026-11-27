package com.eplprematch.backend.game;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;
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

}
