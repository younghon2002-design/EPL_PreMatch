package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.Timestamp;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.FlywayException;
import org.flywaydb.core.api.output.MigrateResult;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

// 11-30 C2 규칙 변경 V13('그 외 팀' 시즌 예측을 규칙 변경으로 환불)을 옛 데이터 위에서 본다: V12까지 적용한 DB에 V11 시절 행을 넣고
// V13을 돌린다. Spring 컨텍스트 없이 Flyway API로(FlywayConcurrentMigrateTests와 같은 틀). 컨테이너 하나에 시나리오마다 새 데이터베이스
class GameRuleChangeMigrationTests {

	private static final String REFUND_TEXT = "규칙 변경으로 환불 · 시즌 특별 예측(그 외 팀) 참여 포인트 반환";

	private static PostgreSQLContainer pg;

	@BeforeAll
	static void start() {
		pg = new PostgreSQLContainer(DockerImageName.parse("postgres:16"));
		pg.start();
	}

	@AfterAll
	static void stop() {
		pg.stop();
	}

	private static String url(String db) {
		return "jdbc:postgresql://" + pg.getHost() + ":" + pg.getMappedPort(5432) + "/" + db;
	}

	/** 새 데이터베이스를 만들고 V12까지 적용 → 그 DB의 JdbcTemplate */
	private static JdbcTemplate databaseAtV12(String db) {
		return databaseAt(db, "12");
	}

	/** 새 데이터베이스를 만들고 target까지 적용 → 그 DB의 JdbcTemplate */
	private static JdbcTemplate databaseAt(String db, String target) {
		new JdbcTemplate(new DriverManagerDataSource(pg.getJdbcUrl(), pg.getUsername(), pg.getPassword()))
			.execute("CREATE DATABASE " + db);
		MigrateResult result = flyway(db, target).migrate();
		assertThat(result.targetSchemaVersion).isEqualTo(target);
		return new JdbcTemplate(new DriverManagerDataSource(url(db), pg.getUsername(), pg.getPassword()));
	}

	/** 그 DB에서 잠금을 기다리는 세션이 생길 때까지 (최대 2.5초: lock_timeout 3초 안에 다음 일을 해야 한다) */
	private static void awaitLockWaiter(JdbcTemplate jdbc, String db) throws InterruptedException {
		long until = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(2_500);
		while (System.nanoTime() < until) {
			Integer waiting = jdbc.queryForObject(
					"SELECT count(*) FROM pg_stat_activity WHERE datname = ? AND wait_event_type = 'Lock'", Integer.class, db);
			if (waiting != null && waiting > 0) {
				return;
			}
			Thread.sleep(20);
		}
		throw new AssertionError("no session started waiting for a lock in " + db);
	}

	/** 이 테스트의 '끝까지 적용'. V14부터(선수 정보 등)는 게임 규칙 변경과 상관없어 V13에서 멈춘다 */
	private static final String V13 = "13";

	private static Flyway flyway(String db, String target) {
		var config = Flyway.configure()
			.dataSource(url(db), pg.getUsername(), pg.getPassword())
			.locations("classpath:db/migration");
		return ((target == null) ? config : config.target(target)).load();
	}

	/** V11 시절 프로필 하나: 시작 1,000P(join) → seasonStake가 있으면 시즌 예측(pick)까지, 잔액·거래 내역이 맞게 */
	private static long profile(JdbcTemplate jdbc, String nickname, boolean loadTest, Integer seasonTeam, int seasonStake,
			String status) {
		int balance = 1000 - seasonStake;
		long id = jdbc.queryForObject("""
				INSERT INTO game_profiles (nickname, nickname_key, agree_age, agree_terms, agree_alerts, recovery_hash, balance,
				                           first_pick_at, load_test, created_at)
				VALUES (?, lower(?), true, true, false, sha256(convert_to(?, 'UTF8')), ?, ?::timestamptz, ?,
				        '2026-11-28T00:00:00Z') RETURNING profile_id
				""", Long.class, nickname, nickname, nickname, balance, (seasonTeam == null) ? null : "2026-11-28T01:00:00Z",
				loadTest);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				VALUES (?, '2026-11-28T00:00:00Z', 'join', '시작 보상', 1000, 1000, 'join')
				""", id);
		if (seasonTeam != null) {
			String name = (seasonTeam == 0) ? "그 외 팀" : "아스널";
			jdbc.update("""
					INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
					VALUES (?, '2026-11-28T01:00:00Z', 'pick', ?, ?, ?, NULL)
					""", id, "시즌 특별 예측 · " + name + " 우승", -seasonStake, balance);
			jdbc.update("""
					INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, status, picked_at)
					VALUES (?, 2026, ?, ?, ?, ?, ?, '2026-11-28T01:00:00Z')
					""", id, seasonTeam, name, seasonStake, (seasonTeam == 0) ? 10.58 : 2.38, status);
		}
		return id;
	}

	private static int balance(JdbcTemplate jdbc, long id) {
		return jdbc.queryForObject("SELECT balance FROM game_profiles WHERE profile_id = ?", Integer.class, id);
	}

	private static int schemaVersion(JdbcTemplate jdbc) {
		return jdbc.queryForObject("SELECT max(version::int) FROM flyway_schema_history WHERE success", Integer.class);
	}

	/** 잔액 = 거래 내역 delta 합 = 마지막 balance_after (GameApi.assertLedgerMatchesBalance와 같다) */
	private static void assertLedgerMatchesBalance(JdbcTemplate jdbc) {
		assertThat(jdbc.queryForList("""
				SELECT p.nickname FROM game_profiles p
				WHERE p.balance <> (SELECT coalesce(sum(delta), 0) FROM game_ledger l WHERE l.profile_id = p.profile_id)
				   OR p.balance <> (SELECT balance_after FROM game_ledger l WHERE l.profile_id = p.profile_id
				                    ORDER BY entry_id DESC LIMIT 1)
				""", String.class)).as("balance = ledger sum = last balance_after").isEmpty();
	}

	@Test
	void pendingOthersSeasonPicksAreRefundedOnceEvenWithTwoInstancesAndCannotComeBack() throws Exception {
		JdbcTemplate jdbc = databaseAtV12("refund_once");
		long three = profile(jdbc, "그외셋", false, 0, 300, "pending");
		long all = profile(jdbc, "그외올인", false, 0, 1000, "pending");
		long arsenal = profile(jdbc, "아스널팬", false, 57, 100, "pending");
		long none = profile(jdbc, "예측없음", false, null, 0, null);
		long k6 = profile(jdbc, "k6-a-1", true, 0, 100, "pending");

		// 서버 두 대가 같은 jar로 동시에 뜬다: V13은 한 번만 적용된다
		CyclicBarrier together = new CyclicBarrier(2);
		ExecutorService pool = Executors.newFixedThreadPool(2);
		int applied = 0;
		try {
			List<Future<MigrateResult>> runs = new ArrayList<>();
			for (int i = 0; i < 2; i++) {
				runs.add(pool.submit(() -> {
					Flyway f = flyway("refund_once", V13);
					together.await(30, TimeUnit.SECONDS);
					return f.migrate();
				}));
			}
			for (Future<MigrateResult> run : runs) {
				MigrateResult result = run.get(120, TimeUnit.SECONDS);
				assertThat(result.success).isTrue();
				applied += result.migrationsExecuted;
			}
		}
		finally {
			pool.shutdownNow();
		}
		assertThat(applied).isOne();
		assertThat(schemaVersion(jdbc)).isEqualTo(13);

		// 대기 중인 그 외 팀만 돌려받고(부하 테스트 프로필도), 아스널·예측 없는 사람은 그대로
		assertThat(balance(jdbc, three)).isEqualTo(1000);
		assertThat(balance(jdbc, all)).isEqualTo(1000);
		assertThat(balance(jdbc, k6)).isEqualTo(1000);
		assertThat(balance(jdbc, arsenal)).isEqualTo(900);
		assertThat(balance(jdbc, none)).isEqualTo(1000);
		assertThat(jdbc.queryForList("SELECT profile_id || ' ' || team_id || ' ' || stake || ' ' || multiplier || ' ' || status "
				+ "FROM game_season_picks", String.class)).containsExactly(arsenal + " 57 100 2.38 pending");
		List<Map<String, Object>> refunds = jdbc.queryForList("""
				SELECT profile_id, type, text, delta, balance_after FROM game_ledger WHERE ref_key = 'rule:season-others'
				ORDER BY profile_id
				""");
		assertThat(refunds).hasSize(3);
		assertThat(refunds).extracting((r) -> ((Number) r.get("profile_id")).longValue()).containsExactly(three, all, k6);
		assertThat(refunds).extracting((r) -> r.get("type")).containsOnly("refund");
		assertThat(refunds).extracting((r) -> r.get("text")).containsOnly(REFUND_TEXT);
		assertThat(refunds).extracting((r) -> r.get("delta")).containsExactly(300, 1000, 100);
		assertThat(refunds).extracting((r) -> r.get("balance_after")).containsExactly(1000, 1000, 1000);
		// 환불은 거래 내역의 마지막 줄, 순이익·첫 예측 시각은 그대로
		assertLedgerMatchesBalance(jdbc);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_profiles WHERE profit <> 0", Integer.class)).isZero();
		assertThat(jdbc.queryForObject("SELECT first_pick_at IS NOT NULL FROM game_profiles WHERE profile_id = ?",
				Boolean.class, three)).isTrue();

		// 다시 migrate해도 할 일이 없다
		assertThat(flyway("refund_once", V13).migrate().migrationsExecuted).isZero();
		assertThat(balance(jdbc, three)).isEqualTo(1000);
		// 유일 키는 (프로필, ref_key): 같은 키가 세 프로필에 하나씩 있고, 한 프로필에 두 번은 못 들어간다
		assertThatThrownBy(() -> jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				VALUES (?, now(), 'refund', 'x', 300, 1300, 'rule:season-others')
				""", three)).isInstanceOf(DuplicateKeyException.class);
		// 이제 그 외 팀(team_id 0)은 저장할 수 없다(교체 중 옛 서버의 저장도)
		assertThatThrownBy(() -> jdbc.update("""
				INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, picked_at)
				VALUES (?, 2026, 0, '그 외 팀', 100, 10.58, now())
				""", none)).isInstanceOf(DataIntegrityViolationException.class);
		jdbc.update("INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, picked_at) "
				+ "VALUES (?, 2026, 64, '리버풀', 100, 50.00, now())", none);
	}

	@Test
	void aSettledOthersSeasonPickStopsV13AndNothingChanges() {
		// 시즌 정산이 없어 생길 수 없지만, 생기면 조용히 넘어가지 않고 V13 전체가 되돌아간다(team_id > 0 CHECK에 걸림)
		JdbcTemplate jdbc = databaseAtV12("settled_other");
		long pending = profile(jdbc, "대기그외", false, 0, 300, "pending");
		long won = profile(jdbc, "정산그외", false, 0, 100, "won");

		assertThatThrownBy(() -> flyway("settled_other", V13).migrate()).isInstanceOf(FlywayException.class)
			.hasMessageContaining("game_season_picks_team_check");
		assertThat(schemaVersion(jdbc)).isEqualTo(12);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM flyway_schema_history WHERE version = '13'", Integer.class))
			.isZero();
		assertThat(balance(jdbc, pending)).isEqualTo(700);
		assertThat(balance(jdbc, won)).isEqualTo(900);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_season_picks WHERE team_id = 0", Integer.class))
			.isEqualTo(2);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE ref_key = 'rule:season-others'",
				Integer.class)).isZero();
	}

	@Test
	void aProfileLockHeldTooLongMakesV13TimeOutAndNothingChanges() throws Exception {
		// 배포 중 옛 서버의 쓰기가 프로필을 잡고 놓지 않으면(다른 연결이 잠근 채) V13은 3초 기다린 뒤 실패하고 아무것도 바꾸지 않는다.
		// 그 외 팀 예측이 없는 프로필이어도 기다린다(1의 전체 잠금: 게임 쓰기를 모두 멈춘 뒤 정리). 잠금이 풀린 뒤 다시 하면(다음 시작) 된다
		JdbcTemplate jdbc = databaseAtV12("lock_timeout");
		long other = profile(jdbc, "잠긴그외", false, 0, 300, "pending");
		long bystander = profile(jdbc, "쓰는중", false, null, 0, null);
		long elapsed;
		Throwable failure = null;
		ExecutorService one = Executors.newSingleThreadExecutor();
		try (Connection holder = DriverManager.getConnection(url("lock_timeout"), pg.getUsername(), pg.getPassword())) {
			holder.setAutoCommit(false);
			try (PreparedStatement lock = holder
				.prepareStatement("SELECT 1 FROM game_profiles WHERE profile_id = ? FOR NO KEY UPDATE")) {
				lock.setLong(1, bystander);
				lock.executeQuery().close();
			}
			long started = System.nanoTime();
			Future<MigrateResult> run = one.submit(() -> flyway("lock_timeout", V13).migrate());
			try {
				run.get(60, TimeUnit.SECONDS);
			}
			catch (ExecutionException ex) {
				failure = ex.getCause();
			}
			catch (TimeoutException ex) {
				// lock_timeout이 없으면 잠금이 풀릴 때까지 끝없이 기다린다: 풀어 주고 실패로 본다
				holder.rollback();
				run.get(60, TimeUnit.SECONDS);
				throw new AssertionError("V13 waited over 60 s for the profile lock (no lock_timeout?)");
			}
			elapsed = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
			holder.rollback();
		}
		finally {
			one.shutdownNow();
		}
		assertThat(failure).as("V13 should fail on the held lock").isInstanceOf(FlywayException.class)
			.hasMessageContaining("55P03");
		// 3초 + Flyway 준비. 위는 10초보다 작게(lock_timeout이 다시 길어지면 걸린다, 11-30 리뷰 M2)
		assertThat(elapsed).as("waited about lock_timeout 3s").isBetween(2_500L, 9_000L);
		assertThat(schemaVersion(jdbc)).isEqualTo(12);
		assertThat(balance(jdbc, other)).isEqualTo(700);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_season_picks WHERE team_id = 0", Integer.class)).isOne();
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE ref_key = 'rule:season-others'",
				Integer.class)).isZero();

		assertThat(flyway("lock_timeout", V13).migrate().migrationsExecuted).isOne();
		assertThat(balance(jdbc, other)).isEqualTo(1000);
		assertLedgerMatchesBalance(jdbc);
	}

	private static String stakeCheck(JdbcTemplate jdbc) {
		return jdbc.queryForObject(
				"SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'game_picks_stake_check'", String.class);
	}

	@Test
	void aLockOnGamePicksHeldTooLongMakesV12TimeOutAndTheOldStakeRuleStays() throws Exception {
		// V12도 같다: 옛 서버의 트랜잭션이 game_picks를 쥐고 있으면 ACCESS EXCLUSIVE를 3초 기다린 뒤 실패하고 DB는 11 그대로다.
		// 잠금이 풀린 뒤 다시 하면(다음 시작) V12·V13이 적용된다
		JdbcTemplate jdbc = databaseAt("v12_lock_timeout", "11");
		long elapsed;
		Throwable failure = null;
		ExecutorService one = Executors.newSingleThreadExecutor();
		try (Connection holder = DriverManager.getConnection(url("v12_lock_timeout"), pg.getUsername(), pg.getPassword())) {
			holder.setAutoCommit(false);
			try (PreparedStatement read = holder.prepareStatement("SELECT count(*) FROM game_picks")) {
				read.executeQuery().close();
			}
			long started = System.nanoTime();
			Future<MigrateResult> run = one.submit(() -> flyway("v12_lock_timeout", V13).migrate());
			try {
				run.get(60, TimeUnit.SECONDS);
			}
			catch (ExecutionException ex) {
				failure = ex.getCause();
			}
			catch (TimeoutException ex) {
				holder.rollback();
				run.get(60, TimeUnit.SECONDS);
				throw new AssertionError("V12 waited over 60 s for game_picks (no lock_timeout?)");
			}
			elapsed = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
			holder.rollback();
		}
		finally {
			one.shutdownNow();
		}
		assertThat(failure).as("V12 should fail on the held table lock").isInstanceOf(FlywayException.class)
			.hasMessageContaining("55P03");
		assertThat(elapsed).as("waited about lock_timeout 3s").isBetween(2_500L, 9_000L);
		assertThat(schemaVersion(jdbc)).isEqualTo(11);
		assertThat(stakeCheck(jdbc)).contains("ARRAY[50, 100, 300, 500]");

		assertThat(flyway("v12_lock_timeout", V13).migrate().migrationsExecuted).isEqualTo(2);
		assertThat(schemaVersion(jdbc)).isEqualTo(13);
		assertThat(stakeCheck(jdbc)).contains("(stake % 10) = 0");
	}

	@Test
	void aWriteInFlightWhenV13StartsIsKeptAndTheRefundIsStampedAfterIt() throws Exception {
		// 옛 서버의 쓰기(출석 +50)가 프로필을 잡고 있는 동안 V13이 시작하면: 기다렸다가 그 쓰기 위에 환불을 더한다(잃어버린 갱신 없음).
		// 환불 시각은 clock_timestamp()라 그 쓰기보다 늦다(now()면 V13 트랜잭션 시작 시각이라 더 이르다, 11-30 리뷰 L5)
		JdbcTemplate jdbc = databaseAtV12("in_flight");
		long other = profile(jdbc, "쓰는중그외", false, 0, 300, "pending");
		ExecutorService one = Executors.newSingleThreadExecutor();
		try (Connection holder = DriverManager.getConnection(url("in_flight"), pg.getUsername(), pg.getPassword())) {
			holder.setAutoCommit(false);
			try (PreparedStatement lock = holder
				.prepareStatement("SELECT balance FROM game_profiles WHERE profile_id = ? FOR NO KEY UPDATE")) {
				lock.setLong(1, other);
				lock.executeQuery().close();
			}
			Future<MigrateResult> run = one.submit(() -> flyway("in_flight", V13).migrate());
			awaitLockWaiter(jdbc, "in_flight");
			try (PreparedStatement checkin = holder.prepareStatement("""
					INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
					VALUES (?, clock_timestamp(), 'checkin', '출석', 50, 750, 'checkin:2026-11-30')
					""")) {
				checkin.setLong(1, other);
				checkin.executeUpdate();
			}
			try (PreparedStatement save = holder
				.prepareStatement("UPDATE game_profiles SET balance = 750 WHERE profile_id = ?")) {
				save.setLong(1, other);
				save.executeUpdate();
			}
			holder.commit();
			assertThat(run.get(60, TimeUnit.SECONDS).migrationsExecuted).isOne();
		}
		finally {
			one.shutdownNow();
		}
		assertThat(balance(jdbc, other)).isEqualTo(1050);
		assertLedgerMatchesBalance(jdbc);
		List<Map<String, Object>> rows = jdbc.queryForList("""
				SELECT type, created_at FROM game_ledger WHERE profile_id = ? AND type IN ('checkin', 'refund') ORDER BY entry_id
				""", other);
		assertThat(rows).extracting((r) -> r.get("type")).containsExactly("checkin", "refund");
		assertThat(((Timestamp) rows.get(1).get("created_at")).toInstant()).as("refund stamped after the write it waited for")
			.isAfterOrEqualTo(((Timestamp) rows.get(0).get("created_at")).toInstant());
	}

}
