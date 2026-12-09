package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.hasKey;
import static org.hamcrest.Matchers.matchesPattern;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.HexFormat;
import java.util.List;

import jakarta.servlet.http.Cookie;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.ResultActions;

/** 프로필·쿠키 세션·복구 코드 (C2). 응답 모양과 오류 문구는 C1(frontend/src/api/local/game.js)과 같다 */
@GameTest
@ExtendWith(OutputCaptureExtension.class)
class GameProfileApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	private ResultActions createRaw(String body, String ip) throws Exception {
		return mvc.perform(post("/api/profile").contentType(MediaType.APPLICATION_JSON).content(body)
			.header("X-Forwarded-For", ip));
	}

	private ResultActions getMe(Cookie cookie) throws Exception {
		return mvc.perform(GameApi.as(get("/api/profile"), cookie));
	}

	@Test
	void createGivesTheC1MePlusARecoveryCodeAndAnHttpOnlyCookie() throws Exception {
		MvcResult r = createRaw(GameApi.profileBody("케인팬"), GameApi.nextIp()).andExpect(status().isOk())
			.andExpect(jsonPath("$.nickname").value("케인팬"))
			.andExpect(jsonPath("$.admin").value(false))
			.andExpect(jsonPath("$.teamId").value(nullValue()))
			.andExpect(jsonPath("$.team").value(nullValue()))
			.andExpect(jsonPath("$.createdAt", matchesPattern(".*Z$")))
			.andExpect(jsonPath("$.storage").value("server"))
			.andExpect(jsonPath("$.equipped.frame").value(nullValue()))
			.andExpect(jsonPath("$.equipped.emblem").value(nullValue()))
			.andExpect(jsonPath("$.equipped.title").value(nullValue()))
			.andExpect(jsonPath("$.equipped.name").value(nullValue()))
			.andExpect(jsonPath("$.equipped", hasKey("bg")))
			.andExpect(jsonPath("$.equipped.bg").value(nullValue()))
			.andExpect(jsonPath("$.stats.picks").value(0))
			.andExpect(jsonPath("$.stats.hits").value(0))
			.andExpect(jsonPath("$.stats.settled").value(0))
			.andExpect(jsonPath("$.stats.bestMultiplier").value(nullValue()))
			.andExpect(jsonPath("$.stats.profit").value(0))
			.andExpect(jsonPath("$.recoveryCode", matchesPattern("[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){3}")))
			.andExpect(jsonPath("$.token").doesNotExist())
			.andReturn();
		String setCookie = r.getResponse().getHeaders("Set-Cookie").get(0);
		assertThat(setCookie).startsWith("epl_game=").contains("Path=/api", "HttpOnly", "SameSite=Lax", "Max-Age=7776000")
			.doesNotContain("Secure", "Domain");
		assertThat(GameApi.token(r)).matches("[A-Za-z0-9_-]{43}");
		// 시작 보상 1,000P가 거래 내역 한 줄로
		assertThat(jdbc.queryForList("SELECT type, text, delta, balance_after, ref_key FROM game_ledger"))
			.containsExactly(java.util.Map.of("type", "join", "text", "시작 보상", "delta", 1000, "balance_after", 1000,
					"ref_key", "join"));
		assertThat(jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class)).isEqualTo(1000);
	}

	@Test
	void theCookieKeepsTheProfileAndNoCookieOrAnUnknownOneIs401() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "손흥민팬");
		getMe(a.cookie()).andExpect(status().isOk()).andExpect(jsonPath("$.nickname").value("손흥민팬"));
		mvc.perform(get("/api/profile")).andExpect(status().isUnauthorized())
			.andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
			.andExpect(jsonPath("$.title").value("Unauthorized"))
			.andExpect(jsonPath("$.detail").value("profile required"));
		MvcResult unknown = getMe(new Cookie("epl_game", "A".repeat(43))).andExpect(status().isUnauthorized()).andReturn();
		// 모르는 토큰이면 쿠키를 지운다 (401 응답에도 Set-Cookie가 남는다)
		assertThat(unknown.getResponse().getHeaders("Set-Cookie")).anySatisfy((h) -> assertThat(h).startsWith("epl_game=;")
			.contains("Max-Age=0", "Path=/api"));
	}

	@Test
	void anExpiredSessionIsGoneAndItsCookieCleared() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "만료테스트");
		jdbc.update("UPDATE game_sessions SET expires_at = now() - interval '1 second'");
		MvcResult r = getMe(a.cookie()).andExpect(status().isUnauthorized()).andReturn();
		assertThat(GameApi.token(r)).isEmpty();
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_sessions", Integer.class)).isZero();
	}

	@Test
	void nicknameAndAgreementRulesInTheC1OrderThenTaken() throws Exception {
		String ip = GameApi.nextIp();
		String ok = "{\"age\":true,\"terms\":true,\"alerts\":true}";
		for (String bad : List.of("가", "가나다라마바사아자차카타파", "<b>", "a'b", "가​나", "가‮나", "  ", "")) {
			createRaw("{\"nickname\":\"" + bad + "\",\"agreements\":" + ok + "}", ip).andExpect(status().isBadRequest())
				.andExpect(jsonPath("$.detail").value("nickname: 2-12 chars"));
		}
		// 닉네임이 먼저, 그다음 동의
		createRaw("{\"nickname\":\"가\"}", ip).andExpect(jsonPath("$.detail").value("nickname: 2-12 chars"));
		createRaw("{\"nickname\":\"동의없음\",\"agreements\":{\"age\":true}}", ip).andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("agreements: required items missing"));
		createRaw("{\"nickname\":\"동의없음\",\"agreements\":{\"age\":\"yes\",\"terms\":true}}", ip)
			.andExpect(status().isBadRequest());
		createRaw("{\"nickname\":\"없는팀\",\"teamId\":999,\"agreements\":" + ok + "}", ip)
			.andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail").value("teamId: invalid"));
		// SignupPage는 select 값(문자열)을 보낸다. 앞뒤 공백은 뺀다
		createRaw("{\"nickname\":\"  아스널팬  \",\"teamId\":\"57\",\"agreements\":" + ok + "}", ip)
			.andExpect(status().isOk()).andExpect(jsonPath("$.nickname").value("아스널팬"))
			.andExpect(jsonPath("$.teamId").value(57)).andExpect(jsonPath("$.team.tla").value("ARS"));
		// 대소문자만 다른 닉네임도 이미 쓰는 닉네임
		createRaw(GameApi.profileBody("Gunner"), ip).andExpect(status().isOk());
		createRaw(GameApi.profileBody("gunner"), ip).andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("nickname: taken"));
		// 예약어: 모델 줄·관리자처럼 보이는 이름, 헤더 없는 k6-
		for (String reserved : List.of("모델 (기준선)", "admin", "Admin123", "k6-abc")) {
			createRaw(GameApi.profileBody(reserved), ip).andExpect(status().isConflict())
				.andExpect(jsonPath("$.detail").value("nickname: taken"));
		}
		assertThat(jdbc.queryForObject("SELECT agree_alerts FROM game_profiles WHERE nickname = '아스널팬'", Boolean.class))
			.isTrue();
	}

	@Test
	void nicknamesThatLookBlankOrLikeAReservedNameAreRefused() throws Exception {
		// 리뷰 ⑪: 한글 채움 문자·U+0020이 아닌 공백은 빈칸처럼 보이는 이름이 된다 → 400
		String ip = GameApi.nextIp();
		for (String blank : List.of("ㅤㅤ", "가ㅤ나", "ᅟᅠ가", "가ﾠ나", "  ", "가 나",
				"가　나", "가 나")) {
			createRaw(GameApi.profileBody(blank), ip).andExpect(status().isBadRequest())
				.andExpect(jsonPath("$.detail").value("nickname: 2-12 chars"));
		}
		// 보통 공백(U+0020)은 그대로 된다
		createRaw(GameApi.profileBody("가 나"), ip).andExpect(status().isOk()).andExpect(jsonPath("$.nickname").value("가 나"));
		// 예약어는 NFKC·소문자·공백과 괄호를 뺀 키로: 모델 줄·관리자·k6-와 비슷한 이름도 409
		for (String lookalike : List.of("모델(기준선)", "모델  (기준선)", "(모델)기준선", "모델（기준선）", "ＡＤＭＩＮ", "ad min",
				"Ad(min)1", "k6 -abc", "ｋ６－abc")) {
			createRaw(GameApi.profileBody(lookalike), ip).andExpect(status().isConflict())
				.andExpect(jsonPath("$.detail").value("nickname: taken"));
		}
		mvc.perform(get("/api/profile/nicknames/check").param("nickname", "모델(기준선)"))
			.andExpect(jsonPath("$.available").value(false));
	}

	@Test
	void aDecomposedHangulNicknameIsStoredAsNfcAndCollidesWithThePrecomposedOne() throws Exception {
		String ip = GameApi.nextIp();
		// 'ᄀ ᅡ ᄂ ᅡ'(분해형 4자) → NFC '가나'(2자)
		createRaw(GameApi.profileBody("가나"), ip).andExpect(status().isOk())
			.andExpect(jsonPath("$.nickname").value("가나"));
		assertThat(jdbc.queryForObject("SELECT nickname FROM game_profiles", String.class)).isEqualTo("가나");
		createRaw(GameApi.profileBody("가나"), ip).andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("nickname: taken"));
		mvc.perform(get("/api/profile/nicknames/check").param("nickname", "가나"))
			.andExpect(jsonPath("$.nickname").value("가나")).andExpect(jsonPath("$.available").value(false));
	}

	@Test
	void k6NicknamesNeedTheLoadTestHeaderAndAreMarked() throws Exception {
		mvc.perform(post("/api/profile").contentType(MediaType.APPLICATION_JSON).content(GameApi.profileBody("k6-abc-1"))
			.header("X-Load-Test", "k6").header("X-Forwarded-For", GameApi.nextIp())).andExpect(status().isOk());
		GameApi.create(mvc, "보통사람");
		assertThat(jdbc.queryForList("SELECT nickname FROM game_profiles WHERE load_test", String.class))
			.containsExactly("k6-abc-1");
	}

	@Test
	void nicknameCheck() throws Exception {
		GameApi.create(mvc, "있는이름");
		mvc.perform(get("/api/profile/nicknames/check?nickname= 있는이름 ")).andExpect(status().isOk())
			.andExpect(jsonPath("$.nickname").value("있는이름")).andExpect(jsonPath("$.available").value(false));
		mvc.perform(get("/api/profile/nicknames/check?nickname=새이름")).andExpect(jsonPath("$.available").value(true));
		mvc.perform(get("/api/profile/nicknames/check?nickname=가")).andExpect(jsonPath("$.available").value(false));
		mvc.perform(get("/api/profile/nicknames/check?nickname=admin")).andExpect(jsonPath("$.available").value(false));
		mvc.perform(get("/api/profile/nicknames/check")).andExpect(jsonPath("$.nickname").value(""))
			.andExpect(jsonPath("$.available").value(false));
	}

	@Test
	void anotherSitesOriginIsForbiddenBeforeAnythingElse() throws Exception {
		mvc.perform(post("/api/profile").contentType(MediaType.APPLICATION_JSON).content("{}")
			.header("Origin", "http://evil.example")).andExpect(status().isForbidden())
			.andExpect(jsonPath("$.detail").value("Origin is not this site"));
		GameApi.Created a = GameApi.create(mvc, "오리진");
		mvc.perform(GameApi.as(delete("/api/profile"), a.cookie()).header("Origin", "http://evil.example"))
			.andExpect(status().isForbidden());
		mvc.perform(GameApi.as(post("/api/profile/logout"), a.cookie()).header("Origin", "null"))
			.andExpect(status().isForbidden());
		// 같은 사이트 Origin은 된다
		mvc.perform(GameApi.as(post("/api/profile/logout"), a.cookie()).header("Origin", "http://localhost"))
			.andExpect(status().isOk());
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_profiles", Integer.class)).isEqualTo(1);
	}

	@Test
	void everyGameWriteRefusesAnotherSitesOriginAndChangesNothing() throws Exception {
		// 리뷰 10절: 시즌 예측·복구·새 코드·알림 PUT·장착에는 403 테스트가 없었다. 게임 쓰기 11개 모두
		GameApi.Created a = GameApi.create(mvc, "모든쓰기");
		byte[] recoveryHash = jdbc.queryForObject("SELECT recovery_hash FROM game_profiles", byte[].class);
		String json = MediaType.APPLICATION_JSON_VALUE;
		List<org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder> writes = List.of(
				post("/api/profile").contentType(json).content(GameApi.profileBody("다른이름")),
				post("/api/profile/logout"),
				post("/api/profile/restore").contentType(json).content("{\"recoveryCode\":\"" + a.recoveryCode() + "\"}"),
				post("/api/profile/recovery-code"),
				delete("/api/profile"),
				org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put("/api/game/picks").contentType(json)
					.content("{\"picks\":{\"990005\":{\"choice\":\"HOME\",\"stake\":50}}}"),
				org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put("/api/game/season-pick")
					.contentType(json).content("{\"teamId\":57,\"stake\":100}"),
				post("/api/me/check-in"),
				org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put("/api/me/alerts").contentType(json)
					.content("{\"teamIds\":[],\"lineup\":false,\"bigChange\":false,\"result\":false,\"gameDeadline\":false}"),
				post("/api/shop/n-blue/purchase"),
				org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put("/api/me/equipped").contentType(json)
					.content("{\"category\":\"name\",\"itemId\":null}"));
		for (var write : writes) {
			mvc.perform(GameApi.as(write, a.cookie()).header("Origin", "http://evil.example"))
				.andExpect(status().isForbidden()).andExpect(jsonPath("$.detail").value("Origin is not this site"));
		}
		// 아무것도 바뀌지 않았다: 프로필 하나, 세션 하나, 거래 내역은 시작 보상뿐, 복구 코드·알림 그대로
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_profiles", Integer.class)).isOne();
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_sessions", Integer.class)).isOne();
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger", Integer.class)).isOne();
		assertThat(jdbc.queryForObject("SELECT recovery_hash FROM game_profiles", byte[].class)).isEqualTo(recoveryHash);
		assertThat(jdbc.queryForObject("SELECT alerts IS NULL FROM game_profiles", Boolean.class)).isTrue();
		getMe(a.cookie()).andExpect(status().isOk());
	}

	@Test
	void aSessionUsedAfterADayIsExtendedAndItsCookieRefreshedOnce() throws Exception {
		// 리뷰 10절: 사용 시각·만료·쿠키는 하루에 한 번만 갱신한다
		GameApi.Created a = GameApi.create(mvc, "하루뒤");
		jdbc.update("UPDATE game_sessions SET last_seen_at = now() - interval '2 days', expires_at = now() + interval '1 day'");
		MvcResult touched = getMe(a.cookie()).andExpect(status().isOk()).andReturn();
		assertThat(GameApi.token(touched)).isEqualTo(a.token());
		assertThat(touched.getResponse().getHeaders("Set-Cookie")).anySatisfy((h) -> assertThat(h)
			.startsWith("epl_game=" + a.token() + ";").contains("Max-Age=7776000", "HttpOnly", "SameSite=Lax", "Path=/api"));
		assertThat(jdbc.queryForObject("SELECT expires_at > now() + interval '89 days' AND last_seen_at > now() - interval '1 minute' "
				+ "FROM game_sessions", Boolean.class)).isTrue();
		// 같은 날 다시 쓰면 갱신하지 않는다(Set-Cookie 없음)
		MvcResult again = getMe(a.cookie()).andExpect(status().isOk()).andReturn();
		assertThat(again.getResponse().getHeaders("Set-Cookie")).isEmpty();
	}

	@Test
	void moreThanThirtyNewProfilesAMinuteFromOneAddressAreTooMany() throws Exception {
		String ip = GameApi.nextIp();
		int ok = 0;
		int tooMany = 0;
		for (int i = 0; i < 61; i++) {
			int s = createRaw(GameApi.profileBody("많이" + i), ip).andReturn().getResponse().getStatus();
			ok += (s == 200) ? 1 : 0;
			tooMany += (s == 429) ? 1 : 0;
		}
		// 1분 고정 창: 61번이면 창이 둘로 갈려도 한 창은 30번을 넘는다
		assertThat(tooMany).isPositive();
		assertThat(ok + tooMany).isEqualTo(61);
		createRaw(GameApi.profileBody("다른주소"), GameApi.nextIp()).andExpect(status().isOk());
		mvc.perform(post("/api/profile").contentType(MediaType.APPLICATION_JSON).content(GameApi.profileBody("넘침"))
			.header("X-Forwarded-For", ip)).andExpect(status().isTooManyRequests())
			.andExpect(jsonPath("$.detail").value("More than 30 new profiles a minute from this address; try again later"));
	}

	@Test
	void logoutEndsOnlyThisBrowsersSession() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "로그아웃");
		MvcResult other = mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"" + a.recoveryCode() + "\"}").header("X-Forwarded-For", GameApi.nextIp()))
			.andExpect(status().isOk()).andReturn();
		Cookie second = new Cookie("epl_game", GameApi.token(other));
		MvcResult out = mvc.perform(GameApi.as(post("/api/profile/logout"), a.cookie())).andExpect(status().isOk())
			.andExpect(content().json("{}")).andReturn();
		assertThat(GameApi.token(out)).isEmpty();
		getMe(a.cookie()).andExpect(status().isUnauthorized());
		getMe(second).andExpect(status().isOk());
		mvc.perform(post("/api/profile/logout")).andExpect(status().isOk());
	}

	@Test
	void restoreWithTheRecoveryCodeOnAnotherDevice() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "복구");
		// 소문자·하이픈 없이·O를 0 대신 써도 같은 코드로 읽는다
		String typed = a.recoveryCode().replace("-", "").toLowerCase().replace('0', 'o');
		MvcResult r = mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"" + typed + "\"}").header("X-Forwarded-For", GameApi.nextIp()))
			.andExpect(status().isOk()).andExpect(jsonPath("$.nickname").value("복구"))
			.andExpect(jsonPath("$.recoveryCode").doesNotExist()).andReturn();
		assertThat(GameApi.token(r)).isNotEqualTo(a.token());
		getMe(new Cookie("epl_game", GameApi.token(r))).andExpect(status().isOk());
		getMe(a.cookie()).andExpect(status().isOk());
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_sessions", Integer.class)).isEqualTo(2);

		String ip = GameApi.nextIp();
		mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"0000-0000-0000-0000\"}").header("X-Forwarded-For", ip))
			.andExpect(status().isNotFound()).andExpect(jsonPath("$.detail").value("profile not found"));
		for (String bad : List.of("{\"recoveryCode\":\"123\"}", "{}", "{\"recoveryCode\":\"UUUU-0000-0000-0000\"}")) {
			mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON).content(bad)
				.header("X-Forwarded-For", ip)).andExpect(status().isBadRequest());
		}
	}

	@Test
	void recoveryAttemptsAreLimitedPerAddress() throws Exception {
		String ip = GameApi.nextIp();
		int tooMany = 0;
		for (int i = 0; i < 21; i++) {
			tooMany += mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
				.content("{\"recoveryCode\":\"0000-0000-0000-0000\"}").header("X-Forwarded-For", ip)).andReturn()
				.getResponse().getStatus() == 429 ? 1 : 0;
		}
		assertThat(tooMany).isPositive();
	}

	@Test
	void newRecoveryCodesAreLimitedPerAddressLikeRecovery() throws Exception {
		// 리뷰 ⑨: 새 코드는 다른 세션을 모두 끊는다. 훔친 쿠키로 되풀이하지 못하게 복구와 같은 IP당 분당 10번(따로 센다)
		GameApi.Created a = GameApi.create(mvc, "새코드제한");
		String ip = GameApi.nextIp();
		for (int i = 0; i < 10; i++) {
			mvc.perform(post("/api/profile/recovery-code").cookie(a.cookie()).header("X-Forwarded-For", ip))
				.andExpect(status().isOk());
		}
		mvc.perform(post("/api/profile/recovery-code").cookie(a.cookie()).header("X-Forwarded-For", ip))
			.andExpect(status().isTooManyRequests())
			.andExpect(jsonPath("$.detail").value("More than 10 new recovery codes a minute from this address; try again later"));
		// IP 제한은 프로필 확인(401)보다 먼저, 복구 횟수와는 따로
		mvc.perform(post("/api/profile/recovery-code").header("X-Forwarded-For", ip)).andExpect(status().isTooManyRequests());
		mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"0000-0000-0000-0000\"}").header("X-Forwarded-For", ip))
			.andExpect(status().isNotFound());
	}

	@Test
	void aNewRecoveryCodeRetiresTheOldOneAndOtherSessions() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "새코드");
		MvcResult other = mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"" + a.recoveryCode() + "\"}").header("X-Forwarded-For", GameApi.nextIp()))
			.andReturn();
		Cookie second = new Cookie("epl_game", GameApi.token(other));
		MvcResult r = mvc.perform(GameApi.as(post("/api/profile/recovery-code"), a.cookie())).andExpect(status().isOk())
			.andReturn();
		String fresh = GameApi.json(r).get("recoveryCode").asString();
		assertThat(fresh).isNotEqualTo(a.recoveryCode());
		getMe(a.cookie()).andExpect(status().isOk());
		getMe(second).andExpect(status().isUnauthorized());
		mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"" + a.recoveryCode() + "\"}").header("X-Forwarded-For", GameApi.nextIp()))
			.andExpect(status().isNotFound());
		mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"" + fresh + "\"}").header("X-Forwarded-For", GameApi.nextIp()))
			.andExpect(status().isOk());
		mvc.perform(post("/api/profile/recovery-code")).andExpect(status().isUnauthorized());
	}

	@Test
	void atMostTenSessionsPerProfile() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "기기많음");
		for (int i = 0; i < 12; i++) {
			mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
				.content("{\"recoveryCode\":\"" + a.recoveryCode() + "\"}").header("X-Forwarded-For", "203.0.113." + i))
				.andExpect(status().isOk());
		}
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_sessions", Integer.class)).isEqualTo(10);
	}

	@Test
	void creatingAnotherProfileEndsTheSessionTheBrowserHad() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "첫프로필");
		mvc.perform(GameApi.as(post("/api/profile"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content(GameApi.profileBody("둘째프로필"))).andExpect(status().isOk());
		getMe(a.cookie()).andExpect(status().isUnauthorized());
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_sessions", Integer.class)).isEqualTo(1);
	}

	@Test
	void deleteRemovesTheProfileAndEverythingWithIt() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "지울사람");
		MvcResult r = mvc.perform(GameApi.as(delete("/api/profile"), a.cookie())).andExpect(status().isOk())
			.andExpect(content().json("{}")).andReturn();
		assertThat(GameApi.token(r)).isEmpty();
		getMe(a.cookie()).andExpect(status().isUnauthorized());
		for (String table : List.of("game_profiles", "game_sessions", "game_ledger")) {
			assertThat(jdbc.queryForObject("SELECT count(*) FROM " + table, Integer.class)).as(table).isZero();
		}
		mvc.perform(delete("/api/profile")).andExpect(status().isUnauthorized());
		// 지운 닉네임은 다시 쓸 수 있다
		GameApi.create(mvc, "지울사람");
	}

	@Test
	void noRawTokenOrRecoveryCodeInTheDatabaseOrTheLog(CapturedOutput output) throws Exception {
		GameApi.Created a = GameApi.create(mvc, "비밀");
		MvcResult restored = mvc.perform(post("/api/profile/restore").contentType(MediaType.APPLICATION_JSON)
			.content("{\"recoveryCode\":\"" + a.recoveryCode() + "\"}").header("X-Forwarded-For", GameApi.nextIp()))
			.andReturn();
		MvcResult rotated = mvc.perform(GameApi.as(post("/api/profile/recovery-code"), a.cookie())).andReturn();
		List<String> secrets = List.of(a.token(), GameApi.token(restored), a.recoveryCode(),
				a.recoveryCode().replace("-", ""), GameApi.json(rotated).get("recoveryCode").asString());
		StringBuilder dump = new StringBuilder();
		for (String table : List.of("game_profiles", "game_sessions", "game_ledger", "game_picks", "game_season_picks",
				"game_owned_items")) {
			jdbc.queryForList("SELECT row_to_json(t)::text FROM " + table + " t", String.class).forEach(dump::append);
		}
		String db = dump.toString();
		assertThat(db).contains("비밀");
		for (String secret : secrets) {
			String hex = HexFormat.of().formatHex(secret.getBytes(java.nio.charset.StandardCharsets.UTF_8));
			assertThat(db).doesNotContain(secret).doesNotContain(hex);
			assertThat(output.getAll()).doesNotContain(secret);
		}
	}

}
