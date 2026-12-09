package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.everyItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.matchesPattern;
import static org.hamcrest.Matchers.nullValue;
import static org.hamcrest.Matchers.startsWith;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.json.JsonAssert;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.support.TransactionTemplate;

import tools.jackson.databind.json.JsonMapper;

/**
 * 예측 게임 GET /api/game, 예측 저장, 시즌 예측 (C2, C1과 같은 모양·문구).
 * dev-seed 11라운드: 예측이 있는 끝나지 않은 경기 990005(Elo 값 있음)·990006·990007·990008이 주요 매치.
 * 990015(연기)·990016(킥오프 지남)은 예측이 없어 고르지 않는다
 */
@GameTest
class GamePicksApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@Autowired
	private TransactionTemplate tx;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	@AfterEach
	void restoreSeed() {
		jdbc.update("DELETE FROM model_results WHERE source_key = 'game-test'");
		jdbc.update("DELETE FROM predictions WHERE match_id IN (990015, 990016)");
		jdbc.update("UPDATE matches SET kickoff_at = date_trunc('hour', now()) + interval '3 days' WHERE match_id = 990006");
		jdbc.update("UPDATE predictions SET p_home = 0.4200, p_draw = 0.2700, p_away = 0.3100 WHERE match_id = 990006");
		jdbc.update("UPDATE matches SET status = 'TIMED', home_score = NULL, away_score = NULL WHERE match_id = 990005");
		jdbc.update("UPDATE matches SET status = 'TIMED' WHERE match_id = 990007");
	}

	@FunctionalInterface
	private interface Call {

		void run() throws Exception;

	}

	/**
	 * 다른 트랜잭션이 이 프로필 행을 holdMillis 동안 쥔다(사용자의 다른 요청). 쥔 지 절반이 지나면 그 트랜잭션 안에서 during을 하고, 그동안
	 * body를 부른다. during의 변경은 잠금이 풀릴 때 함께 커밋된다
	 */
	private void whileHeld(long profileId, long holdMillis, Runnable during, Call body) throws Exception {
		CountDownLatch locked = new CountDownLatch(1);
		Thread holder = new Thread(() -> tx.executeWithoutResult((s) -> {
			jdbc.queryForList("SELECT 1 FROM game_profiles WHERE profile_id = ? FOR NO KEY UPDATE", profileId);
			locked.countDown();
			try {
				Thread.sleep(holdMillis / 2);
				during.run();
				Thread.sleep(holdMillis - holdMillis / 2);
			}
			catch (InterruptedException ex) {
				Thread.currentThread().interrupt();
			}
		}));
		holder.start();
		try {
			assertThat(locked.await(10, TimeUnit.SECONDS)).isTrue();
			body.run();
		}
		finally {
			holder.join();
		}
	}

	private long profileId() {
		return jdbc.queryForObject("SELECT profile_id FROM game_profiles", Long.class);
	}

	private ResultActions save(GameApi.Created a, String picks) throws Exception {
		return mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":" + picks + "}"));
	}

	private ResultActions saveSeason(GameApi.Created a, String body) throws Exception {
		return mvc.perform(GameApi.as(put("/api/game/season-pick"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content(body));
	}

	private int balance() {
		return jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class);
	}

	/** 큰 참여 포인트를 시험하려고 하나뿐인 프로필에 포인트를 준다: 거래 내역 한 줄과 잔액을 함께(잔액 = 거래 합 그대로) */
	private void grant(int points) {
		int after = jdbc.queryForObject("UPDATE game_profiles SET balance = balance + ? RETURNING balance", Integer.class,
				points);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after)
				SELECT profile_id, now(), 'win', '테스트 지급', ?, ? FROM game_profiles
				""", points, after);
	}

	/**
	 * 확률 0 초과 8팀 + 0인 팀: 상위 7팀이 선택지. 58(0.0191 → ×49.86)은 상한 밑, 66(0.019 → ×50.13)과 63(0.001 → ×952.38)은
	 * ×50.00으로 깎인다. 8번째 61(0.0005)과 확률 0인 62는 빠진다
	 */
	private void simulation() {
		simulation("""
				{"items":[{"team":{"id":64},"title":0.30},{"team":{"id":57},"title":0.40},{"team":{"id":65},"title":0.15},
				{"team":{"id":61},"title":0.0005},{"team":{"id":73},"title":0.06},{"team":{"id":62},"title":0},
				{"team":{"id":58},"title":0.0191},{"team":{"id":66},"title":0.019},{"team":{"id":63},"title":0.001}]}""", 0);
	}

	/** 시즌 시뮬레이션 한 건. 나중 것이 이긴다(secondsLater만큼 늦게 적재) */
	private void simulation(String payload, int secondsLater) {
		jdbc.update("""
				INSERT INTO model_results (kind, model_version, generated_at, payload, source_key) VALUES ('simulation',
				'xg-poisson-v1', now() + make_interval(secs => ?), ?::jsonb, 'game-test')
				""", secondsLater, payload);
	}

	@Test
	void theGameWithoutAProfile() throws Exception {
		mvc.perform(get("/api/game")).andExpect(status().isOk())
			.andExpect(jsonPath("$.participants").value(0))
			.andExpect(jsonPath("$.round.matchday").value(11))
			.andExpect(jsonPath("$.round.matches[*].id", contains(990005, 990006, 990007, 990008)))
			// 경기 단위 multiplier (C1 withMultiplier)와 prediction.multiplier가 같다
			.andExpect(jsonPath("$.round.matches[0].multiplier.home").value(3.07))
			.andExpect(jsonPath("$.round.matches[0].multiplier.draw").value(3.66))
			.andExpect(jsonPath("$.round.matches[0].multiplier.away").value(2.21))
			.andExpect(jsonPath("$.round.matches[0].prediction.multiplier.home").value(3.07))
			.andExpect(jsonPath("$.round.matches[0].home.nameKo").value("브라이턴"))
			.andExpect(jsonPath("$.round.matches[0].kickoffAt", matchesPattern(".*Z$")))
			.andExpect(content().string(org.hamcrest.Matchers.containsString("\"myPicks\":{}")))
			.andExpect(jsonPath("$.seasonPick").value(nullValue()))
			.andExpect(jsonPath("$.seasonOptions", hasSize(0)))
			.andExpect(jsonPath("$.seasonDeadline").value("2027-01-31T23:59:00Z"))
			.andExpect(jsonPath("$.balance").value(nullValue()))
			// rules는 아래 theRulesAreExactlyWhatTheScreensRead
			.andExpect(jsonPath("$.leaderboard.scope").value("server"))
			.andExpect(jsonPath("$.leaderboard.model.profit").value(57))
			.andExpect(jsonPath("$.stats").value(nullValue()));
	}

	/**
	 * rules 전체(STRICT: 빠지거나 더한 필드가 없다). 화면이 읽는 이름 그대로(12-09, GamePage.jsx·RulesPage.jsx): 경기
	 * minStake·maxStake·stakeStep, 시즌 seasonMinStake·seasonMaxStake·seasonStakeStep(있으면 화면이 범위로 검사), 처음 값
	 * defaultStake. stakes·seasonStakes는 12-09 전 화면(배포 전에 열어 둔 탭)이 바로 읽는 목록이라 남긴다. seasonMaxMultiplier는
	 * 시즌 예측 배수 상한(12-1)
	 */
	@Test
	void theRulesAreExactlyWhatTheScreensRead() throws Exception {
		String body = mvc.perform(get("/api/game")).andExpect(status().isOk()).andReturn().getResponse()
			.getContentAsString();
		String rules = JsonMapper.builder().build().readTree(body).get("rules").toString();
		JsonAssert.comparator(JsonCompareMode.STRICT).assertIsMatch("""
				{"stakes": [50, 100, 300, 500], "defaultStake": 100, "minStake": 10, "maxStake": 50000, "stakeStep": 10,
				 "seasonStakes": [100, 300, 500, 1000], "seasonMinStake": 10, "seasonMaxStake": 50000, "seasonStakeStep": 10,
				 "seasonMaxMultiplier": 50.00}""", rules);
		// 목록 값도 고를 수 있는 범위 안이다(옛 탭이 보내도 저장된다)
		assertThat(PickService.STAKES).allMatch(PickService.STAKE::allows);
		assertThat(PickService.SEASON_STAKES).allMatch(PickService.STAKE::allows);
	}

	@Test
	void savingTakesTheStakeAndFixesTheMultiplier() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "예측가");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100},\"990006\":{\"choice\":\"DRAW\",\"stake\":50}}")
			.andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(850))
			.andExpect(jsonPath("$.picks['990005'].choice").value("HOME"))
			.andExpect(jsonPath("$.picks['990005'].stake").value(100))
			.andExpect(jsonPath("$.picks['990005'].multiplier").value(3.07))
			.andExpect(jsonPath("$.picks['990005'].status").value("pending"))
			.andExpect(jsonPath("$.picks['990005'].at", matchesPattern(".*Z$")))
			.andExpect(jsonPath("$.picks['990006'].multiplier").value(3.53));
		// 확률이 바뀌어도 저장된 예측의 배수는 그대로, 화면의 배수만 바뀐다
		jdbc.update("UPDATE predictions SET p_home = 0.5000, p_draw = 0.2000, p_away = 0.3000 WHERE match_id = 990006");
		mvc.perform(GameApi.as(get("/api/game"), a.cookie())).andExpect(jsonPath("$.balance").value(850))
			.andExpect(jsonPath("$.myPicks['990006'].multiplier").value(3.53))
			.andExpect(jsonPath("$.round.matches[1].multiplier.draw").value(4.76))
			.andExpect(jsonPath("$.participants").value(1));
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.inPlay").value(150))
			.andExpect(jsonPath("$.potential").value(307 + 176))
			.andExpect(jsonPath("$.history[0].type").value("pick"))
			.andExpect(jsonPath("$.history[0].text", startsWith("예측 · ")))
			.andExpect(jsonPath("$.history[0].delta").value(-50));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void anyStakeFrom10To500InTensIsSavedAndPaidAsAnExactInteger() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "십단위");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":10}}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(990)).andExpect(jsonPath("$.picks['990005'].stake").value(10));
		// 10 → 20: 10 돌려받고 20 참여. 문자열 숫자도 받는다
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":\"20\"}}").andExpect(jsonPath("$.balance").value(980));
		save(a, "{\"990006\":{\"choice\":\"DRAW\",\"stake\":480},\"990008\":{\"choice\":\"AWAY\",\"stake\":500}}")
			.andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(0));
		// 맞히면 받는 포인트 = floor(참여 × 배수): 20 × 3.07 = 61, 480 × 3.53 = 1694.4 → 1694, 500 × 2.16 = 1080
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.inPlay").value(1000))
			.andExpect(jsonPath("$.potential").value(61 + 1694 + 1080));
		mvc.perform(GameApi.as(get("/api/game/me"), a.cookie()))
			.andExpect(jsonPath("$.picks[?(@.match.id == 990006)].payout", contains(1694)));
		jdbc.update("UPDATE matches SET status = 'FINISHED', home_score = 2, away_score = 0 WHERE match_id = 990005");
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.balance").value(61))
			.andExpect(jsonPath("$.history[0].type").value("win"))
			.andExpect(jsonPath("$.history[0].text").value("적중 · 브라이턴 vs 리버풀 (20P × 3.07)"))
			.andExpect(jsonPath("$.history[0].delta").value(61))
			.andExpect(jsonPath("$.profit").value(41));
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta FROM game_ledger ORDER BY entry_id", String.class))
			.containsExactly("join 1000", "pick -10", "refund 10", "pick -20", "pick -480", "pick -500", "win 61");
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void stakesUpTo50000AreSavedAsNumbersOrStringsAndPaidExactly() throws Exception {
		// 12-09: 경기 참여 포인트 10~50,000P(전에는 500P까지). 문자열 숫자도 다섯 자리까지 받는다
		GameApi.Created a = GameApi.create(mvc, "오만");
		grant(149_000);
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":50000},\"990006\":{\"choice\":\"DRAW\",\"stake\":\"49990\"}}")
			.andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(50_010))
			.andExpect(jsonPath("$.picks['990005'].stake").value(50_000))
			.andExpect(jsonPath("$.picks['990006'].stake").value(49_990));
		// 경계 밖은 400이고 아무것도 바뀌지 않는다
		for (String stake : new String[] { "50010", "\"50010\"", "60000", "\"500000\"", "2147483647", "49995" }) {
			save(a, "{\"990008\":{\"choice\":\"AWAY\",\"stake\":" + stake + "}}").andExpect(status().isBadRequest())
				.andExpect(jsonPath("$.detail").value("stake must be 10-50000 in steps of 10"));
		}
		// 잔액 50,010에 50,000 두 개는 409, 하나는 된다
		save(a, "{\"990007\":{\"choice\":\"HOME\",\"stake\":50000},\"990008\":{\"choice\":\"AWAY\",\"stake\":50000}}")
			.andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("balance: insufficient"));
		save(a, "{\"990008\":{\"choice\":\"AWAY\",\"stake\":50000}}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(10));
		// 맞히면: 50,000 × 3.07 = 153,500, 49,990 × 3.53 = 176,464.7 → 176,464, 50,000 × 2.16 = 108,000
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.inPlay").value(149_990))
			.andExpect(jsonPath("$.potential").value(153_500 + 176_464 + 108_000));
		jdbc.update("UPDATE matches SET status = 'FINISHED', home_score = 2, away_score = 0 WHERE match_id = 990005");
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.balance").value(153_510))
			.andExpect(jsonPath("$.history[0].text").value("적중 · 브라이턴 vs 리버풀 (50000P × 3.07)"))
			.andExpect(jsonPath("$.profit").value(103_500));
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta FROM game_ledger ORDER BY entry_id", String.class))
			.containsExactly("join 1000", "win 149000", "pick -50000", "pick -49990", "pick -50000", "win 153500");
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void changingBeforeKickoffRefundsThenTakesTheNewStake() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "변경");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(jsonPath("$.balance").value(900));
		save(a, "{\"990005\":{\"choice\":\"AWAY\",\"stake\":300}}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(700))
			.andExpect(jsonPath("$.picks['990005'].choice").value("AWAY"))
			.andExpect(jsonPath("$.picks['990005'].multiplier").value(2.21));
		// 같은 내용을 다시 보내면 아무것도 안 바뀐다
		save(a, "{\"990005\":{\"choice\":\"AWAY\",\"stake\":300}}").andExpect(jsonPath("$.balance").value(700));
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta FROM game_ledger ORDER BY entry_id", String.class))
			.containsExactly("join 1000", "pick -100", "refund 100", "pick -300");
		assertThat(jdbc.queryForObject("SELECT text FROM game_ledger WHERE type = 'refund'", String.class))
			.isEqualTo("예측 변경 · 브라이턴 vs 리버풀 참여 포인트 반환");
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_picks", Integer.class)).isOne();
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void errorsIn400Then409OrderWithC1Texts() throws Exception {
		mvc.perform(put("/api/game/picks").contentType(MediaType.APPLICATION_JSON).content("{\"picks\":{}}"))
			.andExpect(status().isUnauthorized()).andExpect(jsonPath("$.detail").value("profile required"));
		GameApi.Created a = GameApi.create(mvc, "오류들");
		save(a, "{\"990005\":{\"choice\":\"home\",\"stake\":100}}").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("choice must be HOME, DRAW or AWAY"));
		for (String stake : new String[] { "75", "0", "5", "15", "505", "50010", "100000", "-10", "\"15\"", "\"-10\"",
				"10.5", "null", "\"\"" }) {
			save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":" + stake + "}}").andExpect(status().isBadRequest())
				.andExpect(jsonPath("$.detail").value("stake must be 10-50000 in steps of 10"));
		}
		save(a, "{\"abc\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isBadRequest());
		save(a, "{\"0990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isBadRequest());
		save(a, "[1,2]").andExpect(status().isBadRequest());
		// 400이 409보다 먼저 (주요 매치가 아닌 경기의 틀린 choice)
		save(a, "{\"990014\":{\"choice\":\"X\",\"stake\":100}}").andExpect(status().isBadRequest());
		save(a, "{\"990014\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990014: closed"));
		// 한 경기라도 안 되면 아무것도 저장하지 않는다
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":500},\"990006\":{\"choice\":\"HOME\",\"stake\":500},"
				+ "\"990007\":{\"choice\":\"HOME\",\"stake\":500}}")
			.andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("balance: insufficient"));
		assertThat(balance()).isEqualTo(1000);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_picks", Integer.class)).isZero();
		// 문자열 숫자 참여 포인트도 받는다 (C1 Number(stake)), picks가 없으면 바뀌는 것 없이 200
		save(a, "{\"990007\":{\"choice\":\"DRAW\",\"stake\":\"50\"}}").andExpect(status().isOk());
		mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON).content("{}"))
			.andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(950));
		mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":{}}").header("Origin", "http://evil.example")).andExpect(status().isForbidden());
	}

	@Test
	void kickoffClosesAMatchButAnUnchangedResendStillSaves() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "마감");
		// 990016은 TIMED지만 킥오프가 지났다: 예측을 넣어 주요 매치에 들어오게 해도 마감
		jdbc.update("INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at) "
				+ "VALUES (990016, 'elo-baseline-v1', 0.4, 0.3, 0.3, now() - interval '2 hours')");
		mvc.perform(get("/api/game")).andExpect(jsonPath("$.round.matches[*].id", org.hamcrest.Matchers.hasItem(990016)));
		save(a, "{\"990016\":{\"choice\":\"HOME\",\"stake\":50}}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990016: closed"));
		save(a, "{\"990006\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isOk());
		// 990006이 시작됐다. 화면은 킥오프가 지난 대기 예측도 같이 다시 보낸다 → 같은 항목은 그냥 통과
		jdbc.update("UPDATE matches SET kickoff_at = now() - interval '1 minute' WHERE match_id = 990006");
		save(a, "{\"990006\":{\"choice\":\"HOME\",\"stake\":100},\"990007\":{\"choice\":\"AWAY\",\"stake\":50}}")
			.andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(850));
		save(a, "{\"990006\":{\"choice\":\"DRAW\",\"stake\":100}}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990006: closed"));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aPostponedFeaturedMatchIsClosedEvenBeforeItsKickoff() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "연기경기");
		// 990015는 연기(POSTPONED), 킥오프는 내일: 예측을 넣으면 주요 매치에는 들어오지만 예측은 못 한다
		jdbc.update("INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at) "
				+ "VALUES (990015, 'elo-baseline-v1', 0.4, 0.3, 0.3, now() - interval '2 hours')");
		mvc.perform(get("/api/game")).andExpect(jsonPath("$.round.matches[*].id", org.hamcrest.Matchers.hasItem(990015)));
		save(a, "{\"990015\":{\"choice\":\"HOME\",\"stake\":50}}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990015: closed"));
	}

	@Test
	void aPickTheServerJustVoidedCanBeResentWithOtherChanges() throws Exception {
		// 리뷰 ⑥: 화면은 들고 있던 대기 예측을 다시 보낸다. 그 경기가 연기돼 이 요청의 정산이 방금 무효로 했어도 저장 전체가 409가
		// 되면 안 된다
		GameApi.Created a = GameApi.create(mvc, "무효재전송");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(jsonPath("$.balance").value(900));
		jdbc.update("UPDATE matches SET status = 'POSTPONED' WHERE match_id = 990005");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100},\"990006\":{\"choice\":\"AWAY\",\"stake\":50}}")
			.andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(950))
			.andExpect(jsonPath("$.picks.990005").doesNotExist()).andExpect(jsonPath("$.picks.990006.stake").value(50));
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta FROM game_ledger ORDER BY entry_id", String.class))
			.containsExactly("join 1000", "pick -100", "refund 100", "pick -50");
		// 연기된 경기를 바꾸려 하면(같은 항목이 아님) 그대로 마감
		save(a, "{\"990005\":{\"choice\":\"AWAY\",\"stake\":100}}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990005: closed"));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void moreThanThirtySavesAMinuteForOneProfileAreTooMany() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "많이저장");
		int tooMany = 0;
		for (int i = 0; i < 61; i++) {
			tooMany += save(a, "{}").andReturn().getResponse().getStatus() == 429 ? 1 : 0;
		}
		assertThat(tooMany).isPositive();
		save(a, "{}").andExpect(status().isTooManyRequests())
			.andExpect(jsonPath("$.detail").value("More than 30 prediction saves a minute for this profile; try again later"));
		// 다른 프로필은 따로 센다
		save(GameApi.create(mvc, "다른사람"), "{}").andExpect(status().isOk());
	}

	@Test
	void seasonPickFromTheTopSevenOfTheLatestSimulation() throws Exception {
		simulation();
		GameApi.Created a = GameApi.create(mvc, "시즌예측");
		mvc.perform(GameApi.as(get("/api/game"), a.cookie()))
			// 상위 7팀(확률 순), '그 외 팀'(teamId 0)은 없다 (11-30)
			.andExpect(jsonPath("$.seasonOptions[*].teamId", contains(57, 64, 65, 73, 58, 66, 63)))
			.andExpect(jsonPath("$.seasonOptions[0].team.nameKo").value("아스널"))
			.andExpect(jsonPath("$.seasonOptions[0].p").value(0.40))
			.andExpect(jsonPath("$.seasonOptions[0].multiplier").value(2.38))
			.andExpect(jsonPath("$.seasonOptions[0].label").value(nullValue()))
			.andExpect(jsonPath("$.seasonOptions[*].multiplier", contains(2.38, 3.17, 6.35, 15.87, 49.86, 50.00, 50.00)))
			// 배수만 깎이고 확률은 그대로
			.andExpect(jsonPath("$.seasonOptions[6].p").value(0.001))
			.andExpect(jsonPath("$.seasonOptions[*].label", everyItem(nullValue())));
		saveSeason(a, "{\"teamId\":57,\"stake\":100}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(900))
			.andExpect(jsonPath("$.seasonPick.teamId").value(57))
			.andExpect(jsonPath("$.seasonPick.name").value("아스널"))
			.andExpect(jsonPath("$.seasonPick.stake").value(100))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(2.38))
			.andExpect(jsonPath("$.seasonPick.status").value("pending"));
		// 같은 팀·같은 포인트면 그대로, 바꾸면 환불 후 새로. 7번째 풀럼은 상한 ×50.00으로 저장된다
		saveSeason(a, "{\"teamId\":57,\"stake\":100}").andExpect(jsonPath("$.balance").value(900));
		saveSeason(a, "{\"teamId\":\"63\",\"stake\":300}").andExpect(jsonPath("$.balance").value(700))
			.andExpect(jsonPath("$.seasonPick.name").value("풀럼"))
			.andExpect(jsonPath("$.seasonPick.teamId").value(63))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(50.00));
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta || ' ' || text FROM game_ledger ORDER BY entry_id",
				String.class)).containsExactly("join 1000 시작 보상", "pick -100 시즌 특별 예측 · 아스널 우승",
						"refund 100 시즌 특별 예측 변경 · 참여 포인트 반환", "pick -300 시즌 특별 예측 · 풀럼 우승");
		// 맞히면 300 × 50.00 = 15,000
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.inPlay").value(300))
			.andExpect(jsonPath("$.potential").value(15000));
		// 새 시뮬레이션에서 풀럼 확률이 올라도 저장된 배수는 그대로, 화면의 배수만 바뀐다
		simulation("{\"items\":[{\"team\":{\"id\":63},\"title\":0.5},{\"team\":{\"id\":57},\"title\":0.3}]}", 1);
		mvc.perform(GameApi.as(get("/api/game"), a.cookie())).andExpect(jsonPath("$.seasonPick.teamId").value(63))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(50.00))
			.andExpect(jsonPath("$.seasonOptions[*].teamId", contains(63, 57)))
			.andExpect(jsonPath("$.seasonOptions[0].multiplier").value(1.90))
			.andExpect(jsonPath("$.participants").value(1));
		// 옛 '그 외 팀'(0), 선택지에 없는 팀, 확률 0인 팀은 400
		for (String teamId : new String[] { "0", "\"0\"", "64", "62", "61" }) {
			saveSeason(a, "{\"teamId\":" + teamId + ",\"stake\":100}").andExpect(status().isBadRequest())
				.andExpect(jsonPath("$.detail").value("teamId: invalid"));
		}
		saveSeason(a, "{\"teamId\":57,\"stake\":55}").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("stake must be 10-50000 in steps of 10"));
		// 잔액 700 + 돌려받을 300 = 1,000까지는 된다. 경기 예측 500P를 하면 200 + 300 < 1,000
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":500}}").andExpect(jsonPath("$.balance").value(200));
		saveSeason(a, "{\"teamId\":57,\"stake\":1000}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("balance: insufficient"));
		saveSeason(a, "{\"teamId\":57,\"stake\":500}").andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(0))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(3.17));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aSavedTeamThatFellOutOfTheTopSevenCanBeResentUnchanged() throws Exception {
		// 11-30: 저장한 팀이 나중에 상위 7팀 밖으로 밀려나도 같은 팀·같은 포인트 재전송은 그대로(경기 예측의 '같은 항목 통과'와 같은 뜻)
		simulation();
		GameApi.Created a = GameApi.create(mvc, "밀려난팀");
		saveSeason(a, "{\"teamId\":63,\"stake\":300}").andExpect(jsonPath("$.balance").value(700));
		simulation("{\"items\":[{\"team\":{\"id\":57},\"title\":0.5},{\"team\":{\"id\":64},\"title\":0.3}]}", 1);
		// 저장된 예측은 그대로(대기, 저장 때 배수)
		mvc.perform(GameApi.as(get("/api/game"), a.cookie()))
			.andExpect(jsonPath("$.seasonOptions[*].teamId", contains(57, 64)))
			.andExpect(jsonPath("$.seasonPick.teamId").value(63))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(50.00))
			.andExpect(jsonPath("$.seasonPick.status").value("pending"));
		saveSeason(a, "{\"teamId\":63,\"stake\":300}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(700))
			.andExpect(jsonPath("$.seasonPick.teamId").value(63))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(50.00));
		saveSeason(a, "{\"teamId\":\"63\",\"stake\":\"300\"}").andExpect(status().isOk());
		// 그 팀으로 포인트만 바꾸기, 다른 밖의 팀은 400(새로 고를 수 없다). 팀·포인트가 둘 다 틀리면 teamId 400이 먼저(그대로)
		for (String body : new String[] { "{\"teamId\":63,\"stake\":500}", "{\"teamId\":65,\"stake\":300}",
				"{\"teamId\":63,\"stake\":7}" }) {
			saveSeason(a, body).andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail").value("teamId: invalid"));
		}
		saveSeason(a, "{\"teamId\":57,\"stake\":7}").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("stake must be 10-50000 in steps of 10"));
		assertThat(balance()).isEqualTo(700);
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta FROM game_ledger ORDER BY entry_id", String.class))
			.containsExactly("join 1000", "pick -300");
		// 선택지 안의 팀으로는 바꿀 수 있다: 환불 후 새로, 배수는 그때 값
		saveSeason(a, "{\"teamId\":57,\"stake\":100}").andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(900))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(1.90));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void seasonStakesAreTheSameRangeAsMatchStakes() throws Exception {
		// 12-09: 시즌 예측도 10~50,000P, 10P 단위(전에는 100·300·500·1000만)
		simulation();
		GameApi.Created a = GameApi.create(mvc, "시즌범위");
		grant(99_000);
		for (String stake : new String[] { "5", "15", "50010", "\"50010\"", "0", "-10", "55" }) {
			saveSeason(a, "{\"teamId\":57,\"stake\":" + stake + "}").andExpect(status().isBadRequest())
				.andExpect(jsonPath("$.detail").value("stake must be 10-50000 in steps of 10"));
		}
		saveSeason(a, "{\"teamId\":57,\"stake\":10}").andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(99_990))
			.andExpect(jsonPath("$.seasonPick.stake").value(10));
		saveSeason(a, "{\"teamId\":63,\"stake\":\"50000\"}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(50_000)).andExpect(jsonPath("$.seasonPick.stake").value(50_000))
			.andExpect(jsonPath("$.seasonPick.multiplier").value(50.00));
		// 맞히면 50,000 × 50.00 = 2,500,000 (시즌 배수 상한, int 안)
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.inPlay").value(50_000))
			.andExpect(jsonPath("$.potential").value(2_500_000));
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta FROM game_ledger ORDER BY entry_id", String.class))
			.containsExactly("join 1000", "win 99000", "pick -10", "refund 10", "pick -50000");
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aSeasonPickSavedFromTheOldListStaysAndCanMoveToAnyStake() throws Exception {
		// 12-09 전 서버가 목록 값(300P)으로 저장한 시즌 예측(배수 1.11은 지금 선택지와 다른 저장 때 값): 같은 내용 재전송은 그대로,
		// 목록에 없던 값으로도 바꿀 수 있다
		simulation();
		GameApi.Created a = GameApi.create(mvc, "옛목록");
		jdbc.update("""
				INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, picked_at)
				SELECT profile_id, 2026, 57, '아스널', 300, 1.11, now() FROM game_profiles
				""");
		jdbc.update("UPDATE game_profiles SET balance = 700");
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after)
				SELECT profile_id, now(), 'pick', '시즌 특별 예측 · 아스널 우승', -300, 700 FROM game_profiles
				""");
		saveSeason(a, "{\"teamId\":57,\"stake\":300}").andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(700))
			.andExpect(jsonPath("$.seasonPick.stake").value(300)).andExpect(jsonPath("$.seasonPick.multiplier").value(1.11));
		saveSeason(a, "{\"teamId\":57,\"stake\":750}").andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(250))
			.andExpect(jsonPath("$.seasonPick.stake").value(750)).andExpect(jsonPath("$.seasonPick.multiplier").value(2.38));
		assertThat(jdbc.queryForList("SELECT type || ' ' || delta FROM game_ledger ORDER BY entry_id", String.class))
			.containsExactly("join 1000", "pick -300", "refund 300", "pick -750");
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aSimulationWithNoUsableTeamHasNoOptions() throws Exception {
		// 전에는 이때도 '그 외 팀'(p 1, ×0.95) 하나가 나왔다. 이제 시뮬레이션이 없을 때와 같다
		simulation("{\"items\":[{\"team\":{\"id\":62},\"title\":0},{\"team\":{\"id\":99999},\"title\":0.5}]}", 0);
		GameApi.Created a = GameApi.create(mvc, "쓸팀없음");
		mvc.perform(GameApi.as(get("/api/game"), a.cookie())).andExpect(jsonPath("$.seasonOptions", hasSize(0)));
		saveSeason(a, "{\"teamId\":62,\"stake\":100}").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("teamId: invalid"));
	}

	@Test
	void anUnchangedSeasonPickKeepsWhatItsUpkeepJustSettled() throws Exception {
		// 리뷰 ①: 같은 시즌 예측 재전송이 정산만 커밋하고 잔액을 저장하지 않았다
		simulation();
		GameApi.Created a = GameApi.create(mvc, "그대로시즌");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isOk());
		saveSeason(a, "{\"teamId\":57,\"stake\":100}").andExpect(jsonPath("$.balance").value(800));
		jdbc.update("UPDATE matches SET status = 'FINISHED', home_score = 2, away_score = 0 WHERE match_id = 990005");
		// 같은 내용이라 시즌 예측은 그대로, 그 안의 내 정산(적중 100 × 3.07 = 307)은 저장된다
		saveSeason(a, "{\"teamId\":57,\"stake\":100}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(1107)).andExpect(jsonPath("$.seasonPick.stake").value(100));
		assertThat(balance()).isEqualTo(1107);
		assertThat(jdbc.queryForObject("SELECT profit FROM game_profiles", Integer.class)).isEqualTo(207);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void anUnchangedSeasonPickKeepsTheWeeklyRefillItsUpkeepJustGave() throws Exception {
		simulation();
		GameApi.Created a = GameApi.create(mvc, "그대로지급");
		saveSeason(a, "{\"teamId\":57,\"stake\":1000}").andExpect(jsonPath("$.balance").value(0));
		// 0P에 대기 중인 경기 예측이 없다 → 다음 쓰기의 upkeep이 이번 주 기본 지급 +300
		saveSeason(a, "{\"teamId\":57,\"stake\":1000}").andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(300));
		assertThat(balance()).isEqualTo(300);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void withoutASimulationThereIsNoSeasonPick() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "시뮬없음");
		saveSeason(a, "{\"teamId\":57,\"stake\":100}").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("teamId: invalid"));
	}

	// ── 같은 토큰으로 동시에 ──

	private Callable<Integer> saving(GameApi.Created a, String picks) {
		return () -> mvc.perform(put("/api/game/picks").cookie(a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":" + picks + "}")).andReturn().getResponse().getStatus();
	}

	@Test
	void concurrentSavesNeverOverspend() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "동시예측");
		List<Callable<Integer>> tasks = new ArrayList<>();
		for (int i = 0; i < 4; i++) {
			for (int id : List.of(990005, 990006, 990007)) {
				tasks.add(saving(a, "{\"" + id + "\":{\"choice\":\"HOME\",\"stake\":500}}"));
			}
		}
		List<Integer> statuses = GameApi.concurrently(tasks);
		assertThat(statuses).containsOnly(200, 409);
		// 1,000P로 500P 예측은 두 경기까지만
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_picks", Integer.class)).isEqualTo(2);
		assertThat(balance()).isZero();
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void twentyIdenticalSavesAtOnceTakeTheStakeOnce() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "같은요청");
		List<Callable<Integer>> tasks = new ArrayList<>();
		for (int i = 0; i < 20; i++) {
			tasks.add(saving(a, "{\"990005\":{\"choice\":\"DRAW\",\"stake\":100}}"));
		}
		assertThat(GameApi.concurrently(tasks)).containsOnly(200);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE type = 'pick'", Integer.class)).isOne();
		assertThat(balance()).isEqualTo(900);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void concurrentChangesOfOneMatchEndConsistent() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "번갈아");
		List<Callable<Integer>> tasks = new ArrayList<>();
		for (int i = 0; i < 10; i++) {
			tasks.add(saving(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}"));
			tasks.add(saving(a, "{\"990005\":{\"choice\":\"AWAY\",\"stake\":300}}"));
		}
		assertThat(GameApi.concurrently(tasks)).containsOnly(200);
		int stake = jdbc.queryForObject("SELECT stake FROM game_picks", Integer.class);
		assertThat(balance()).isEqualTo(1000 - stake);
		int picks = jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE type = 'pick'", Integer.class);
		int refunds = jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE type = 'refund'", Integer.class);
		assertThat(refunds).isEqualTo(picks - 1);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aProfileLockedLongerThanTheLockTimeoutAnswers503Busy() throws Exception {
		// 리뷰 ②: lock_timeout(55P03)이 500으로 나갔다. 다른 요청이 프로필 행을 3초 쥐면 2초 뒤 503
		GameApi.Created a = GameApi.create(mvc, "잠긴사람");
		whileHeld(profileId(), 3000, () -> {
		}, () -> save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isServiceUnavailable())
			.andExpect(jsonPath("$.detail").value("Busy; try again in a moment")));
		assertThat(balance()).isEqualTo(1000);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_picks", Integer.class)).isZero();
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void theKickoffIsCheckedWithTheTimeAfterTheLockWait() throws Exception {
		// 리뷰 ⑦: 시각을 잠금 전에 잡아서, 킥오프 직전 요청이 잠금을 기다리는 동안 킥오프가 지나도 저장됐다.
		// 990006 킥오프 0.8초 뒤, 다른 요청이 프로필을 1.5초 쥔다 → 잠금을 얻은 때는 킥오프 뒤라 마감
		GameApi.Created a = GameApi.create(mvc, "늦은저장");
		jdbc.update("UPDATE matches SET kickoff_at = ? WHERE match_id = 990006",
				Account.at(java.time.Instant.now().plusMillis(800)));
		whileHeld(profileId(), 1500, () -> {
		}, () -> save(a, "{\"990006\":{\"choice\":\"HOME\",\"stake\":50}}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990006: closed")));
		assertThat(balance()).isEqualTo(1000);
	}

	@Test
	void aMatchPostponedWhileTheRequestWaitedForTheLockIsClosed() throws Exception {
		// 리뷰 ⑦: 경기 상태도 잠근 뒤 다시 읽는다(요청 앞의 경기 요약은 TIMED였다)
		GameApi.Created a = GameApi.create(mvc, "기다린사이");
		whileHeld(profileId(), 1200, () -> jdbc.update("UPDATE matches SET status = 'POSTPONED' WHERE match_id = 990007"),
				() -> save(a, "{\"990007\":{\"choice\":\"DRAW\",\"stake\":50}}").andExpect(status().isConflict())
					.andExpect(jsonPath("$.detail").value("match 990007: closed")));
		assertThat(balance()).isEqualTo(1000);
	}

}
