package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import com.eplprematch.backend.match.DisplayPrediction;
import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.match.Outcome;
import com.eplprematch.backend.match.RewardMultiplier;
import com.eplprematch.backend.team.TeamSummary;

/** 보상 배수(프론트 toMultiplier와 같은 값), 정수 지급, KST 날짜·주, 주요 매치 고르기(featured.js와 같은 순서) */
class GameHelpersTests {

	// ── 보상 배수: 기대값은 frontend/src/lib/prob.js toMultiplier를 node로 계산한 값 ──

	@ParameterizedTest
	@CsvSource({ "0.3100, 3.07", "0.2600, 3.66", "0.4300, 2.21", "0.5000, 1.90", "0.2800, 3.40", "0.2400, 3.97",
			"0.4800, 1.98", "0.0001, 9523.81", "0.9999, 0.95", "0.4200, 2.27", "0.2700, 3.53", "0.1600, 5.95" })
	void multiplierMatchesTheFrontendFormula(String p, String expected) {
		BigDecimal m = RewardMultiplier.of(new BigDecimal(p));
		assertThat(m).isEqualTo(new BigDecimal(expected));
		assertThat(m.scale()).isEqualTo(2);
	}

	@Test
	void noProbabilityHasNoMultiplier() {
		assertThat(RewardMultiplier.of((BigDecimal) null)).isNull();
		assertThat(RewardMultiplier.of(BigDecimal.ZERO)).isNull();
		RewardMultiplier m = RewardMultiplier.of(new BigDecimal("0.3100"), new BigDecimal("0.2600"), new BigDecimal("0.4300"));
		assertThat(m.of(Outcome.HOME)).isEqualTo(new BigDecimal("3.07"));
		assertThat(m.of(Outcome.DRAW)).isEqualTo(new BigDecimal("3.66"));
		assertThat(m.of(Outcome.AWAY)).isEqualTo(new BigDecimal("2.21"));
	}

	@ParameterizedTest
	@CsvSource({ "100, 1.13, 113", "300, 1.13, 339", "50, 1.14, 57", "300, 1.15, 345", "100, 2.35, 235", "50, 3.07, 153",
			"500, 0.95, 475", "500, 9523.81, 4761905",
			// 12-09 최대 50,000P: 확률 0.0001(numeric(5,4) 최소)의 배수 9523.81, 배수 열 최대 9999.99, 시즌 상한 50.00 모두 int 안
			"50000, 9523.81, 476190500", "50000, 9999.99, 499999500", "50000, 50.00, 2500000", "49990, 3.53, 176464" })
	void payoutIsTheExactFloor(int stake, String multiplier, int expected) {
		assertThat(RewardMultiplier.payout(stake, new BigDecimal(multiplier))).isEqualTo(expected);
	}

	/**
	 * 정수 지급 전수·표본: 10~500P 전부 × 배수 0.95~100.00 전부(+ 큰 값 표본, 11-30 전수). 12-09에 참여 포인트가 50,000P까지 넓어져
	 * 510~50,000P 전부는 배수 표본(0.95부터 0.97 간격 + 큰 값), 시즌은 참여 포인트 표본 × 0.01~50.00(상한) 전부. 모두 payout = 정확한
	 * floor(참여 × 배수). 같은 조합을 소수(double)로 계산하면 틀리는 경우가 실제로 있다
	 */
	@Test
	void payoutIsTheExactFloorForEveryStakeAndMultiplier() {
		int checked = 0;
		int doubleWrong = 0;
		String firstDoubleWrong = null;
		List<String> wrong = new ArrayList<>();
		List<long[]> cases = new ArrayList<>();
		for (int stake = 10; stake <= 500; stake += 10) {
			for (long cents = 95; cents <= 10_000; cents++) {
				cases.add(new long[] { stake, cents });
			}
			for (long cents : new long[] { 52_381, 95_238, 952_381, 999_999 }) {
				cases.add(new long[] { stake, cents });
			}
		}
		for (int stake = 510; stake <= PickService.STAKE.max(); stake += PickService.STAKE.step()) {
			for (long cents = 95; cents <= 10_000; cents += 97) {
				cases.add(new long[] { stake, cents });
			}
			for (long cents : new long[] { 52_381, 95_238, 952_381, 999_999 }) {
				cases.add(new long[] { stake, cents });
			}
		}
		for (int stake : new int[] { 10, 100, 1000, 9_990, 10_000, 49_990, 50_000 }) {
			for (long cents = 1; cents <= 5_000; cents++) {
				cases.add(new long[] { stake, cents });
			}
		}
		for (long[] c : cases) {
			int stake = (int) c[0];
			BigDecimal m = BigDecimal.valueOf(c[1], 2);
			int expected = BigDecimal.valueOf(stake).multiply(m).setScale(0, java.math.RoundingMode.FLOOR).intValueExact();
			if (RewardMultiplier.payout(stake, m) != expected && wrong.size() < 5) {
				wrong.add(stake + " x " + m);
			}
			if ((int) Math.floor(stake * m.doubleValue()) != expected) {
				doubleWrong++;
				firstDoubleWrong = (firstDoubleWrong == null) ? stake + " x " + m : firstDoubleWrong;
			}
			checked++;
		}
		assertThat(wrong).as("payout != exact floor").isEmpty();
		assertThat(checked).isEqualTo(50 * (9_906 + 4) + 4_950 * (103 + 4) + 7 * 5_000);
		// 소수 계산(프론트 C1의 Math.floor(stake * m))이면 틀리는 조합이 있다: 정수 계산이 필요한 이유
		assertThat(doubleWrong).as("double floor wrong, e.g. " + firstDoubleWrong).isPositive();
		System.out.println("payout exhaustive: " + checked + " cases, double floor wrong " + doubleWrong + " (e.g. "
				+ firstDoubleWrong + ")");
	}

	// ── 503 Busy: 잠시 뒤 다시 하면 되는 SQLState (spring-jdbc 7은 55P03을 잠금 실패로 분류하지 않는다) ──

	@Test
	void lockTimeoutDeadlockAndSerializationFailuresAreBusy() {
		for (String state : List.of("55P03", "40P01", "40001")) {
			java.sql.SQLException sql = new java.sql.SQLException("x", state);
			assertThat(GameTx.busy(new org.springframework.jdbc.UncategorizedSQLException("task", "SQL", sql))).as(state)
				.isTrue();
		}
		assertThat(GameTx.busy(new org.springframework.dao.CannotAcquireLockException("lock"))).isTrue();
		assertThat(GameTx.busy(new org.springframework.dao.DuplicateKeyException("dup",
				new java.sql.SQLException("dup", "23505")))).isFalse();
		assertThat(GameTx.busy(new IllegalStateException("settled twice"))).isFalse();
	}

	// ── 게임 읽기 캐시 (리뷰 ⑬) ──

	@Test
	void theReadCacheKeepsAValueForItsTtlAndZeroMeansNoCache() {
		long[] now = { 1_000 };
		int[] loads = { 0 };
		TtlCache<Integer> cache = new TtlCache<>(10_000, () -> now[0], () -> ++loads[0]);
		assertThat(cache.get()).isOne();
		now[0] += 9_999;
		assertThat(cache.get()).isOne();
		now[0] += 1;
		assertThat(cache.get()).isEqualTo(2);
		assertThat(loads[0]).isEqualTo(2);
		// 읽다가 예외가 나면 기억하지 않는다
		TtlCache<Integer> failing = new TtlCache<>(10_000, () -> now[0], () -> {
			throw new IllegalStateException("db down");
		});
		org.assertj.core.api.Assertions.assertThatThrownBy(failing::get).isInstanceOf(IllegalStateException.class);
		// ttl 0: 늘 다시 읽는다
		TtlCache<Integer> off = new TtlCache<>(0, () -> now[0], () -> ++loads[0]);
		assertThat(off.get()).isEqualTo(3);
		assertThat(off.get()).isEqualTo(4);
	}

	// ── KST ──

	@Test
	void kstDayAndMondayStartWeek() {
		// 2026-11-29(일) 14:59Z = KST 11-29 23:59, 15:00Z = KST 11-30(월) 00:00
		assertThat(KstCalendar.day(Instant.parse("2026-11-29T14:59:59Z"))).isEqualTo(LocalDate.parse("2026-11-29"));
		assertThat(KstCalendar.day(Instant.parse("2026-11-29T15:00:00Z"))).isEqualTo(LocalDate.parse("2026-11-30"));
		assertThat(KstCalendar.weekMonday(Instant.parse("2026-11-29T14:59:59Z"))).isEqualTo(LocalDate.parse("2026-11-23"));
		assertThat(KstCalendar.weekMonday(Instant.parse("2026-11-29T15:00:00Z"))).isEqualTo(LocalDate.parse("2026-11-30"));
	}

	// ── 주요 매치 ──

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final TeamSummary T = new TeamSummary(1, "A", "A", "AAA", "에이", null);

	private static int nextId = 1;

	private static MatchSummary match(int matchday, String kickoff, String status, String model, Double eloHome,
			Double eloAway) {
		JsonNode features = (eloHome == null) ? null
				: JSON.createObjectNode().put("eloHome", eloHome).put("eloAway", eloAway);
		DisplayPrediction p = (model == null) ? null
				: new DisplayPrediction(model, new BigDecimal("0.4000"), new BigDecimal("0.3000"), new BigDecimal("0.3000"),
						Instant.parse("2026-11-01T00:00:00Z"), features);
		return new MatchSummary(nextId++, (short) 2026, (short) matchday, Instant.parse(kickoff), status, T, T, null, null, p);
	}

	private static List<Integer> ids(FeaturedRound.Round r) {
		return r.matches().stream().map(MatchSummary::id).toList();
	}

	@Test
	void currentRoundIsTheFirstWithAnUnfinishedMatchElseTheLast() {
		List<MatchSummary> all = new ArrayList<>();
		all.add(match(1, "2026-08-01T14:00:00Z", "FINISHED", "elo-baseline-v1", null, null));
		MatchSummary open = match(2, "2026-08-08T14:00:00Z", "TIMED", "elo-baseline-v1", null, null);
		all.add(open);
		all.add(match(3, "2026-08-15T14:00:00Z", "TIMED", "elo-baseline-v1", null, null));
		FeaturedRound.Round r = FeaturedRound.of(all);
		assertThat(r.matchday()).isEqualTo(2);
		assertThat(ids(r)).containsExactly(open.id());

		List<MatchSummary> done = List.of(match(1, "2026-08-01T14:00:00Z", "FINISHED", "elo-baseline-v1", null, null),
				match(2, "2026-08-08T14:00:00Z", "FINISHED", "elo-baseline-v1", null, null));
		FeaturedRound.Round last = FeaturedRound.of(done);
		assertThat(last.matchday()).isEqualTo(2);
		assertThat(last.matches()).isEmpty();
		assertThat(FeaturedRound.of(List.of()).matchday()).isNull();

		// 반쯤 끝난 라운드도 이번 라운드다 (끝난 경기는 고르지 않는다)
		MatchSummary playedInRound4 = match(4, "2026-08-22T14:00:00Z", "FINISHED", "elo-baseline-v1", null, null);
		MatchSummary leftInRound4 = match(4, "2026-08-23T14:00:00Z", "TIMED", "elo-baseline-v1", null, null);
		MatchSummary round5 = match(5, "2026-08-29T14:00:00Z", "TIMED", "elo-baseline-v1", null, null);
		FeaturedRound.Round half = FeaturedRound.of(List.of(playedInRound4, leftInRound4, round5));
		assertThat(half.matchday()).isEqualTo(4);
		assertThat(ids(half)).containsExactly(leftInRound4.id());
	}

	@Test
	void aPostponedOrCancelledMatchDoesNotHoldItsRound() {
		// 리뷰 ③: 5라운드의 남은 경기가 연기·취소뿐이면 이번 라운드는 6라운드다 (예전에는 5라운드에 묶여 모두 마감)
		for (String status : List.of("POSTPONED", "CANCELLED")) {
			MatchSummary played = match(5, "2026-09-12T14:00:00Z", "FINISHED", "elo-baseline-v1", null, null);
			MatchSummary setAside = match(5, "2026-09-13T14:00:00Z", status, "elo-baseline-v1", null, null);
			MatchSummary next = match(6, "2026-09-19T14:00:00Z", "TIMED", "elo-baseline-v1", null, null);
			FeaturedRound.Round r = FeaturedRound.of(List.of(played, setAside, next));
			assertThat(r.matchday()).as(status).isEqualTo(6);
			assertThat(ids(r)).as(status).containsExactly(next.id());
		}
		// 남은 경기가 하나라도 있으면 그 라운드 그대로 (연기 경기도 후보에는 남는다: 프론트 featured.js와 같다)
		MatchSummary left = match(7, "2026-09-26T14:00:00Z", "TIMED", "elo-baseline-v1", null, null);
		MatchSummary postponed = match(7, "2026-09-27T14:00:00Z", "POSTPONED", "elo-baseline-v1", null, null);
		MatchSummary round8 = match(8, "2026-10-03T14:00:00Z", "TIMED", "elo-baseline-v1", null, null);
		FeaturedRound.Round r7 = FeaturedRound.of(List.of(left, postponed, round8));
		assertThat(r7.matchday()).isEqualTo(7);
		assertThat(ids(r7)).containsExactly(left.id(), postponed.id());
		// AWARDED(몰수 등)는 끝난 경기: 라운드를 붙잡지 않고 후보도 아니다 (리뷰 ⑧)
		MatchSummary awarded = match(10, "2026-10-24T14:00:00Z", "AWARDED", "elo-baseline-v1", null, null);
		MatchSummary round11 = match(11, "2026-10-31T14:00:00Z", "TIMED", "elo-baseline-v1", null, null);
		assertThat(FeaturedRound.of(List.of(awarded, round11)).matchday()).isEqualTo(11);
		assertThat(FeaturedRound.pick(List.of(awarded, round11))).containsExactly(round11);
		// 모두 끝나거나 연기됐으면 마지막 라운드
		assertThat(FeaturedRound.of(List.of(match(9, "2026-10-17T14:00:00Z", "POSTPONED", "elo-baseline-v1", null, null)))
			.matchday()).isEqualTo(9);
	}

	@Test
	void preferredModelByEloSumThenKickoffThenTheRestByKickoff() {
		MatchSummary a = match(5, "2026-09-01T14:00:00Z", "TIMED", "xg-poisson-v1", 1500.0, 1500.0); // 3000
		MatchSummary b = match(5, "2026-09-02T14:00:00Z", "TIMED", "xg-poisson-v1", 1800.0, 1700.0); // 3500
		MatchSummary c = match(5, "2026-09-01T12:00:00Z", "TIMED", "elo-baseline-v1", 2000.0, 2000.0); // 다른 모델 → 나머지
		MatchSummary d = match(5, "2026-08-31T12:00:00Z", "SCHEDULED", "xg-poisson-v1", null, null); // Elo 없음 → 나머지
		MatchSummary e = match(5, "2026-09-03T14:00:00Z", "TIMED", "xg-poisson-v1", 1500.0, 1500.0); // a와 같은 합, 킥오프 늦음
		MatchSummary noPrediction = match(5, "2026-08-30T12:00:00Z", "TIMED", null, null, null); // 고르지 않음
		MatchSummary finished = match(5, "2026-08-29T12:00:00Z", "FINISHED", "xg-poisson-v1", 2500.0, 2500.0);
		MatchSummary f = match(5, "2026-09-04T14:00:00Z", "TIMED", "xg-poisson-v1", null, null);
		FeaturedRound.Round r = FeaturedRound.of(List.of(a, b, c, d, e, noPrediction, finished, f));
		assertThat(ids(r)).containsExactly(b.id(), a.id(), e.id(), d.id(), c.id());
	}

	@Test
	void withoutThePreferredModelTheMostCommonModelIsRankedFirstSeenWinsTies() {
		MatchSummary a = match(7, "2026-10-01T14:00:00Z", "TIMED", "logreg-v1", 1000.0, 1000.0);
		MatchSummary b = match(7, "2026-10-01T15:00:00Z", "TIMED", "elo-baseline-v1", 1500.0, 1500.0);
		MatchSummary c = match(7, "2026-10-01T16:00:00Z", "TIMED", "elo-baseline-v1", 1400.0, 1400.0);
		MatchSummary d = match(7, "2026-10-01T17:00:00Z", "TIMED", "logreg-v1", 1900.0, 1900.0);
		MatchSummary e = match(7, "2026-10-01T18:00:00Z", "TIMED", "elo-baseline-v1", 1300.0, 1300.0);
		assertThat(ids(FeaturedRound.of(List.of(a, b, c, d, e)))).containsExactly(b.id(), c.id(), e.id(), a.id(), d.id());
		// 개수가 같으면 먼저 나온 모델(logreg-v1)
		assertThat(ids(FeaturedRound.of(List.of(a, b, d, c)))).containsExactly(d.id(), a.id(), b.id(), c.id());
	}

	@Test
	void atMostFiveAndSameKickoffGoesById() {
		List<MatchSummary> all = new ArrayList<>();
		for (int i = 0; i < 7; i++) {
			all.add(match(9, "2026-10-10T14:00:00Z", "TIMED", "elo-baseline-v1", null, null));
		}
		assertThat(ids(FeaturedRound.of(all))).containsExactly(all.get(0).id(), all.get(1).id(), all.get(2).id(),
				all.get(3).id(), all.get(4).id());
	}

}
