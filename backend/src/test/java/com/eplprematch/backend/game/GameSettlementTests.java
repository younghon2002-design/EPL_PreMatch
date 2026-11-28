package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Clock;
import java.time.Duration;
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
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * 정산 (C2): 끝난 경기는 한 번만 지급, 연기·취소는 반환, 요청 한 번의 전체 정산은 상한 안에서.
 * 예측은 API로 주요 매치(990005~990008)에 넣고 그 경기를 테스트 안에서 끝낸다(끝나면 시드 상태로 되돌린다)
 */
@GameTest
class GameSettlementTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@Autowired
	private SettlementService settlement;

	@Autowired
	private GameTx gameTx;

	@Autowired
	private TransactionTemplate tx;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	@AfterEach
	void restoreSeed() {
		jdbc.update("UPDATE matches SET status = 'TIMED', home_score = NULL, away_score = NULL "
				+ "WHERE match_id IN (990005, 990006, 990007, 990008)");
		// 킥오프를 옮긴 테스트(14일 무효)를 위해 시드와 같은 상대 시각으로
		jdbc.update("UPDATE matches SET kickoff_at = date_trunc('hour', now()) + interval '2 days' WHERE match_id = 990005");
		jdbc.update("UPDATE matches SET kickoff_at = date_trunc('hour', now()) + interval '3 days' WHERE match_id = 990006");
		GameApi.reset(jdbc);
	}

	private ResultActions save(GameApi.Created a, String picks) throws Exception {
		return mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":" + picks + "}"));
	}

	private void finish(int matchId, int home, int away) {
		jdbc.update("UPDATE matches SET status = 'FINISHED', home_score = ?, away_score = ? WHERE match_id = ?", home, away,
				matchId);
	}

	private int count(String sql) {
		return jdbc.queryForObject(sql, Integer.class);
	}

	@Test
	void aHitPaysTheFixedMultiplierAndAMissWritesAZeroLine() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "정산");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100},\"990006\":{\"choice\":\"AWAY\",\"stake\":50}}")
			.andExpect(jsonPath("$.balance").value(850));
		finish(990005, 2, 1);
		finish(990006, 1, 1);
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(1157))
			.andExpect(jsonPath("$.inPlay").value(0))
			.andExpect(jsonPath("$.profit").value(157))
			.andExpect(jsonPath("$.history[0].type").value("miss"))
			.andExpect(jsonPath("$.history[0].text").value("빗나감 · 맨체스터 시티 vs 아스널 (참여 50P)"))
			.andExpect(jsonPath("$.history[0].delta").value(0))
			.andExpect(jsonPath("$.history[1].type").value("win"))
			.andExpect(jsonPath("$.history[1].text").value("적중 · 브라이턴 vs 리버풀 (100P × 3.07)"))
			.andExpect(jsonPath("$.history[1].delta").value(307));
		mvc.perform(GameApi.as(get("/api/profile"), a.cookie())).andExpect(jsonPath("$.stats.picks").value(2))
			.andExpect(jsonPath("$.stats.hits").value(1))
			.andExpect(jsonPath("$.stats.settled").value(2))
			.andExpect(jsonPath("$.stats.bestMultiplier").value(3.07))
			.andExpect(jsonPath("$.stats.profit").value(157));
		mvc.perform(GameApi.as(get("/api/game/leaderboard"), a.cookie())).andExpect(jsonPath("$.me.rank").value(1))
			.andExpect(jsonPath("$.top[0].profit").value(157));
		assertThat(jdbc.queryForList("SELECT status || ' ' || payout FROM game_picks ORDER BY match_id", String.class))
			.containsExactly("won 307", "lost 0");
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aWriteSettlesMyFinishedPredictionFirst() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "먼저정산");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":500},\"990006\":{\"choice\":\"HOME\",\"stake\":500}}")
			.andExpect(jsonPath("$.balance").value(0));
		finish(990005, 3, 0);
		// 아무도 전체 정산을 부르지 않았어도, 내 쓰기가 내 것을 먼저 정산해 그 포인트로 예측한다
		save(a, "{\"990007\":{\"choice\":\"DRAW\",\"stake\":300}}").andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(1535 - 300));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aSettledPredictionResentAsItIsPassesButCannotChange() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "정산뒤");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}");
		finish(990005, 0, 1);
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.balance").value(900));
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100},\"990006\":{\"choice\":\"HOME\",\"stake\":50}}")
			.andExpect(status().isOk()).andExpect(jsonPath("$.picks['990005'].status").value("lost"));
		save(a, "{\"990005\":{\"choice\":\"AWAY\",\"stake\":100}}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990005: closed"));
	}

	@Test
	void postponedOrCancelledPredictionsAreRefundedAndRemoved() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "연기");
		save(a, "{\"990007\":{\"choice\":\"HOME\",\"stake\":300},\"990008\":{\"choice\":\"AWAY\",\"stake\":100}}");
		jdbc.update("UPDATE matches SET status = 'POSTPONED' WHERE match_id = 990007");
		jdbc.update("UPDATE matches SET status = 'CANCELLED' WHERE match_id = 990008");
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.balance").value(1000))
			.andExpect(jsonPath("$.inPlay").value(0))
			.andExpect(jsonPath("$.history[1].type").value("refund"))
			.andExpect(jsonPath("$.history[1].text").value("경기 연기·취소 · 토트넘 홋스퍼 vs 첼시 참여 포인트 반환"))
			.andExpect(jsonPath("$.history[1].delta").value(300));
		assertThat(count("SELECT count(*) FROM game_picks")).isZero();
		assertThat(count("SELECT count(*) FROM game_ledger WHERE ref_key LIKE 'void:%'")).isEqualTo(2);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void finishedWithoutAScoreWaits() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "점수없음");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}");
		jdbc.update("UPDATE matches SET status = 'FINISHED' WHERE match_id = 990005");
		mvc.perform(GameApi.as(get("/api/game"), a.cookie())).andExpect(status().isOk());
		// 내 쓰기(같은 잠금 안의 내 정산)도 점수 없는 경기를 건드리지 않는다
		mvc.perform(GameApi.as(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post("/api/me/check-in"),
				a.cookie())).andExpect(status().isOk());
		assertThat(jdbc.queryForObject("SELECT status FROM game_picks", String.class)).isEqualTo("pending");
	}

	@Test
	void someoneElseLookingAtTheRankingSettlesEveryone() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "안들어옴");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}");
		finish(990005, 2, 0);
		// a는 아무 요청도 하지 않는다. 프로필 없는 방문자가 랭킹을 보면 정산된다
		mvc.perform(get("/api/game/leaderboard")).andExpect(jsonPath("$.top[0].name").value("안들어옴"))
			.andExpect(jsonPath("$.top[0].profit").value(207));
		assertThat(jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class)).isEqualTo(1207);
	}

	// ── 한 번만: 여러 요청·여러 서버가 동시에 ──

	@Test
	void manyConcurrentRequestsPayEachPredictionOnce() throws Exception {
		List<GameApi.Created> people = new ArrayList<>();
		for (int i = 0; i < 6; i++) {
			GameApi.Created p = GameApi.create(mvc, "동시정산" + i);
			save(p, "{\"990005\":{\"choice\":\"" + (i % 2 == 0 ? "HOME" : "AWAY") + "\",\"stake\":100},"
					+ "\"990006\":{\"choice\":\"DRAW\",\"stake\":50}}").andExpect(status().isOk());
			people.add(p);
		}
		finish(990005, 1, 0);
		finish(990006, 2, 2);
		List<Callable<Integer>> tasks = new ArrayList<>();
		for (GameApi.Created p : people) {
			tasks.add(() -> mvc.perform(get("/api/me/wallet").cookie(p.cookie())).andReturn().getResponse().getStatus());
			tasks.add(() -> mvc.perform(get("/api/game")).andReturn().getResponse().getStatus());
			tasks.add(() -> settlement.sweepOnce());
		}
		GameApi.concurrently(tasks);
		// 남은 것이 있으면 다음 요청이 잇는다
		for (int i = 0; i < 5 && count("SELECT count(*) FROM game_picks WHERE status = 'pending'") > 0; i++) {
			mvc.perform(get("/api/game")).andExpect(status().isOk());
		}
		assertThat(count("SELECT count(*) FROM game_picks WHERE status = 'pending'")).isZero();
		assertThat(count("SELECT count(*) FROM game_ledger WHERE type IN ('win', 'miss')")).isEqualTo(12);
		assertThat(count("SELECT count(*) FROM (SELECT ref_key FROM game_ledger WHERE ref_key LIKE 'settle:%' "
				+ "GROUP BY profile_id, ref_key HAVING count(*) > 1) d")).isZero();
		// 홈 적중 100 × 3.07 = 307, 무승부 적중 50 × 3.53 = 176 (floor)
		assertThat(jdbc.queryForList("SELECT balance FROM game_profiles ORDER BY profile_id", Integer.class))
			.containsExactly(1333, 1026, 1333, 1026, 1333, 1026);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void theSameProfileSettledByFourServersAtOncePaysOnce() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "네서버");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":500}}");
		finish(990005, 1, 0);
		long id = jdbc.queryForObject("SELECT profile_id FROM game_profiles", Long.class);
		List<Callable<Integer>> tasks = new ArrayList<>();
		for (int i = 0; i < 4; i++) {
			tasks.add(() -> gameTx.run(() -> {
				Account account = Account.lock(jdbc, id, Clock.systemUTC());
				int n = settlement.settleOwn(account);
				account.save();
				return n;
			}));
		}
		List<Integer> settled = GameApi.concurrently(tasks);
		assertThat(settled.stream().mapToInt(Integer::intValue).sum()).isOne();
		assertThat(jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class)).isEqualTo(500 + 1535);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	// ── 요청 한 번의 상한 ──

	/** n명이 시드의 끝난 경기 matchIds에 대기 예측을 하나씩 (SQL로 바로) */
	private void pendingOnFinishedSeedMatches(int people, int... matchIds) {
		jdbc.update("""
				INSERT INTO game_profiles (nickname, nickname_key, agree_age, agree_terms, agree_alerts, recovery_hash, balance,
				                           first_pick_at, created_at)
				SELECT 'cap' || i, 'cap' || i, true, true, false, sha256(convert_to('cap' || i, 'UTF8')), 1000, now(), now()
				FROM generate_series(1, ?) i
				""", people);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				SELECT profile_id, now(), 'join', '시작 보상', 1000, 1000, 'join' FROM game_profiles
				""");
		for (int m : matchIds) {
			jdbc.update("""
					INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, picked_at)
					SELECT profile_id, ?, 'HOME', 50, 2.00, now() FROM game_profiles
					""", m);
		}
		jdbc.update("UPDATE game_profiles SET balance = balance - 50 * ?", matchIds.length);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after)
				SELECT profile_id, now(), 'pick', '예측', -50 * ?, balance FROM game_profiles
				""", matchIds.length);
	}

	/** 상한만 바꾼 정산 (기본값 경기 2·프로필 200, 시간은 넉넉히 두어 경기·프로필 상한만 본다) */
	private SettlementService capped(int maxMatches, int maxProfiles, Duration maxTime) {
		return new SettlementService(jdbc, gameTx, Clock.systemUTC(), new GameProperties("2027-01-31T23:59:00Z",
				Duration.ofDays(90), Duration.ofSeconds(2),
				new GameProperties.Settle(Duration.ZERO, maxMatches, maxProfiles, maxTime),
				new GameProperties.Limits(30, 10, 30), Duration.ZERO));
	}

	/** 다른 트랜잭션이 이 프로필 행을 잡고 있는 동안 body를 부른다 (사용자가 쓰고 있는 프로필) */
	private void whileLocked(long profileId, Runnable body) throws Exception {
		CountDownLatch locked = new CountDownLatch(1);
		CountDownLatch release = new CountDownLatch(1);
		Thread holder = new Thread(() -> tx.executeWithoutResult((s) -> {
			jdbc.queryForList("SELECT 1 FROM game_profiles WHERE profile_id = ? FOR NO KEY UPDATE", profileId);
			locked.countDown();
			try {
				release.await(10, TimeUnit.SECONDS);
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
			release.countDown();
			holder.join();
		}
	}

	@Test
	void oneSweepSettlesAtMostTwoFinishedMatchesOldestFirst() {
		// 킥오프 순: 990001(10-31) → 990003(11-01) → 990011(11-02) → 990013(11-03) → 990012(11-04): 끝난 경기 5개
		pendingOnFinishedSeedMatches(3, 990001, 990003, 990011, 990012, 990013);
		SettlementService sweep = capped(2, 200, Duration.ofSeconds(30));
		assertThat(sweep.sweepOnce()).isEqualTo(6);
		assertThat(jdbc.queryForList("SELECT DISTINCT match_id FROM game_picks WHERE status <> 'pending' ORDER BY 1",
				Integer.class)).containsExactly(990001, 990003);
		assertThat(sweep.sweepOnce()).isEqualTo(6);
		assertThat(sweep.sweepOnce()).isEqualTo(3);
		assertThat(sweep.sweepOnce()).isZero();
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void oneSweepTriesAtMostTwoHundredProfiles() {
		pendingOnFinishedSeedMatches(205, 990001);
		SettlementService sweep = capped(2, 200, Duration.ofSeconds(60));
		assertThat(sweep.sweepOnce()).isEqualTo(200);
		assertThat(sweep.sweepOnce()).isEqualTo(5);
	}

	@Test
	void outOfTimeStillSettlesOneProfileSoEveryRequestMakesProgress() {
		pendingOnFinishedSeedMatches(4, 990001);
		SettlementService noTime = capped(2, 200, Duration.ZERO);
		assertThat(noTime.sweepOnce()).isOne();
		assertThat(noTime.sweepOnce()).isOne();
		assertThat(count("SELECT count(*) FROM game_picks WHERE status = 'pending'")).isEqualTo(2);
	}

	@Test
	void deletingProfilesWhileSweepsRunNeitherWaitsForeverNorLeavesRows() throws Exception {
		// 리뷰 10절: 프로필 삭제(연쇄 삭제)와 전체 정산이 동시에. 둘 다 프로필 행을 먼저 잠그므로 서로 기다리다 멈추지 않는다
		for (int round = 0; round < 5; round++) {
			List<GameApi.Created> people = new ArrayList<>();
			for (int i = 0; i < 3; i++) {
				GameApi.Created p = GameApi.create(mvc, "삭제정산" + round + i);
				save(p, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isOk());
				people.add(p);
			}
			finish(990005, 1, 0);
			List<Callable<Integer>> tasks = new ArrayList<>();
			for (GameApi.Created p : people) {
				tasks.add(() -> mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders
					.delete("/api/profile").cookie(p.cookie())).andReturn().getResponse().getStatus());
				tasks.add(() -> settlement.sweepOnce());
			}
			List<Integer> results = GameApi.concurrently(tasks);
			for (int i = 0; i < results.size(); i += 2) {
				assertThat(results.get(i)).as("DELETE").isEqualTo(200);
			}
			for (String table : List.of("game_profiles", "game_sessions", "game_ledger", "game_picks")) {
				assertThat(count("SELECT count(*) FROM " + table)).as(table).isZero();
			}
			jdbc.update("UPDATE matches SET status = 'TIMED', home_score = NULL, away_score = NULL WHERE match_id = 990005");
		}
	}

	@Test
	void anAwardedResultWithAScoreSettlesLikeAFinishedOne() throws Exception {
		// 리뷰 ⑧: AWARDED(몰수 등)는 점수가 있으면 FINISHED처럼 정산하고, 모델 기준선에도 들어간다
		GameApi.Created a = GameApi.create(mvc, "몰수승");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isOk());
		int modelBefore = GameApi.json(mvc.perform(get("/api/game/leaderboard")).andReturn()).get("model").get("profit")
			.asInt();
		jdbc.update("UPDATE matches SET status = 'AWARDED', home_score = 3, away_score = 0 WHERE match_id = 990005");
		mvc.perform(get("/api/me/wallet").cookie(a.cookie())).andExpect(jsonPath("$.balance").value(1207));
		assertThat(jdbc.queryForObject("SELECT status FROM game_picks", String.class)).isEqualTo("won");
		// 모델의 990005 예측은 AWAY(0.43)라 50P를 잃는다
		mvc.perform(get("/api/game/leaderboard")).andExpect(jsonPath("$.model.profit").value(modelBefore - 50));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aPickStillPendingFourteenDaysAfterKickoffIsVoided() throws Exception {
		// 리뷰 ⑧: 중단(SUSPENDED)·점수 없는 종료처럼 결과가 오지 않는 경기의 대기 예측은 킥오프 14일 뒤 반환·삭제
		GameApi.Created a = GameApi.create(mvc, "오래대기");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100},\"990006\":{\"choice\":\"AWAY\",\"stake\":50}}")
			.andExpect(jsonPath("$.balance").value(850));
		jdbc.update("UPDATE matches SET status = 'SUSPENDED', kickoff_at = now() - interval '15 days' WHERE match_id = 990005");
		jdbc.update("UPDATE matches SET status = 'FINISHED', kickoff_at = now() - interval '13 days' WHERE match_id = 990006");
		// 990005(15일)는 돌려받고, 990006(13일, 점수 없음)은 아직 기다린다
		mvc.perform(get("/api/me/wallet").cookie(a.cookie())).andExpect(jsonPath("$.balance").value(950));
		assertThat(jdbc.queryForList("SELECT match_id FROM game_picks", Integer.class)).containsExactly(990006);
		assertThat(jdbc.queryForObject("SELECT text FROM game_ledger WHERE ref_key LIKE 'void:%'", String.class))
			.startsWith("경기 결과 없음(킥오프 14일 지남) · ");
		// 14일이 지나면 점수 없는 FINISHED도 무효 (전체 정산)
		jdbc.update("UPDATE matches SET kickoff_at = now() - interval '15 days' WHERE match_id = 990006");
		assertThat(settlement.sweepOnce()).isOne();
		assertThat(count("SELECT count(*) FROM game_picks")).isZero();
		assertThat(jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class)).isEqualTo(1000);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void oneProfileThatCannotBeSettledDoesNotStopTheSweepForTheOthers() throws Exception {
		// 리뷰 ⑤: 한 프로필의 예외가 sweep을 끝내서, profile_id 순 목록의 같은 자리에서 매번 멈췄다
		pendingOnFinishedSeedMatches(3, 990001);
		long poisoned = jdbc.queryForObject("SELECT min(profile_id) FROM game_profiles", Long.class);
		// 그 예측의 정산 키가 이미 있다(손상된 데이터) → 그 프로필만 'settled twice'로 되돌아간다
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				SELECT p.profile_id, now(), 'miss', '손상', 0, g.balance, 'settle:' || p.pick_id
				FROM game_picks p JOIN game_profiles g ON g.profile_id = p.profile_id WHERE p.profile_id = ?
				""", poisoned);
		assertThat(capped(2, 200, Duration.ofSeconds(30)).sweepOnce()).isEqualTo(2);
		assertThat(jdbc.queryForObject("SELECT status FROM game_picks WHERE profile_id = ?", String.class, poisoned))
			.isEqualTo("pending");
		assertThat(count("SELECT count(*) FROM game_picks WHERE status <> 'pending'")).isEqualTo(2);
		// 랭킹 읽기(전체 정산이 또 그 프로필에서 실패)도 그대로 200
		mvc.perform(get("/api/game/leaderboard")).andExpect(status().isOk());
	}

	@Test
	void aPostponedPickWhoseRefundKeyIsAlreadyThereIsNotDeletedWithoutARefund() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "환불키");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}").andExpect(status().isOk());
		long pick = jdbc.queryForObject("SELECT pick_id FROM game_picks", Long.class);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				SELECT profile_id, now(), 'refund', '손상', 0, balance, 'void:' || ? FROM game_profiles
				""", pick);
		jdbc.update("UPDATE matches SET status = 'POSTPONED' WHERE match_id = 990005");
		// 내 읽기 앞 정산이 실패해도 응답은 그대로
		mvc.perform(get("/api/me/wallet").cookie(a.cookie())).andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(900));
		assertThat(settlement.sweepOnce()).isZero();
		// 예전에는 add 결과를 무시해 예측만 지우고 환불 없이 커밋했다
		assertThat(count("SELECT count(*) FROM game_picks")).isOne();
		assertThat(jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class)).isEqualTo(900);
	}

	@Test
	void theTimeLimitHoldsEvenWhenTheFirstProfileSettlesNothing() throws Exception {
		// 리뷰 ④: 상한을 '정산한 수'로 세서, 앞 프로필이 잠겨(0개) 있으면 시간 상한 없이 목록 끝까지 돌았다
		pendingOnFinishedSeedMatches(3, 990001);
		long first = jdbc.queryForObject("SELECT min(profile_id) FROM game_profiles", Long.class);
		SettlementService noTime = capped(2, 200, Duration.ZERO);
		int[] settled = { -1 };
		whileLocked(first, () -> settled[0] = noTime.sweepOnce());
		// 첫 프로필(잠김)만 시도하고 시간이 다 돼 멈춘다. 다른 두 프로필은 다음 요청 몫
		assertThat(settled[0]).isZero();
		assertThat(count("SELECT count(*) FROM game_picks WHERE status = 'pending'")).isEqualTo(3);
		assertThat(noTime.sweepOnce()).isOne();
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void theSweepSkipsAProfileSomeoneIsWritingAndThatRequestSettlesIt() throws Exception {
		pendingOnFinishedSeedMatches(2, 990001);
		long busy = jdbc.queryForObject("SELECT min(profile_id) FROM game_profiles", Long.class);
		CountDownLatch locked = new CountDownLatch(1);
		CountDownLatch release = new CountDownLatch(1);
		Thread holder = new Thread(() -> tx.executeWithoutResult((s) -> {
			jdbc.queryForList("SELECT 1 FROM game_profiles WHERE profile_id = ? FOR NO KEY UPDATE", busy);
			locked.countDown();
			try {
				release.await(10, TimeUnit.SECONDS);
			}
			catch (InterruptedException ex) {
				Thread.currentThread().interrupt();
			}
		}));
		holder.start();
		assertThat(locked.await(10, TimeUnit.SECONDS)).isTrue();
		long started = System.nanoTime();
		assertThat(settlement.sweepOnce()).isOne();
		// 잠긴 프로필을 기다리지 않는다
		assertThat(Duration.ofNanos(System.nanoTime() - started)).isLessThan(Duration.ofSeconds(1));
		release.countDown();
		holder.join();
		assertThat(jdbc.queryForObject("SELECT status FROM game_picks WHERE profile_id = ?", String.class, busy))
			.isEqualTo("pending");
		assertThat(settlement.sweepOnce()).isOne();
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

}
