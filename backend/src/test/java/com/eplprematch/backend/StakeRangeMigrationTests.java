package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.util.List;
import java.util.Map;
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
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

// 12-09 C2 규칙 변경 V20(경기·시즌 참여 포인트 10~50,000P, 10P 단위)을 옛 데이터 위에서 본다: V19까지 적용한 DB에 옛 규칙으로 저장된
// 예측(경기 50·250·500, 시즌 100·1000)을 넣고 V20을 돌린다. GameRuleChangeMigrationTests(V12·V13)와 같은 틀
class StakeRangeMigrationTests {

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

	private static Flyway flyway(String db, String target) {
		return Flyway.configure().dataSource(url(db), pg.getUsername(), pg.getPassword())
			.locations("classpath:db/migration").target(target).load();
	}

	/** 새 데이터베이스를 만들고 V19까지 적용 → 그 DB의 JdbcTemplate. 예측할 경기 990901 하나 */
	private static JdbcTemplate databaseAtV19(String db) {
		new JdbcTemplate(new DriverManagerDataSource(pg.getJdbcUrl(), pg.getUsername(), pg.getPassword()))
			.execute("CREATE DATABASE " + db);
		MigrateResult result = flyway(db, "19").migrate();
		assertThat(result.targetSchemaVersion).isEqualTo("19");
		JdbcTemplate jdbc = new JdbcTemplate(new DriverManagerDataSource(url(db), pg.getUsername(), pg.getPassword()));
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status)
				VALUES (990901, 2026, 15, '2026-12-13T15:00:00Z', 57, 61, 'TIMED'),
				       (990902, 2026, 14, '2026-12-06T15:00:00Z', 61, 57, 'FINISHED')
				""");
		return jdbc;
	}

	/** 옛 규칙으로 저장된 프로필: 시작 1,000P → 경기 예측(대기) → 시즌 예측. 잔액·거래 내역이 맞게 */
	private static long profile(JdbcTemplate jdbc, String nickname, int matchStake, int seasonStake) {
		int balance = 1000 - matchStake - seasonStake;
		long id = jdbc.queryForObject("""
				INSERT INTO game_profiles (nickname, nickname_key, agree_age, agree_terms, agree_alerts, recovery_hash, balance,
				                           first_pick_at, created_at)
				VALUES (?, lower(?), true, true, false, sha256(convert_to(?, 'UTF8')), ?, '2026-12-01T00:00:00Z',
				        '2026-11-28T00:00:00Z')
				RETURNING profile_id
				""", Long.class, nickname, nickname, nickname, balance);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key) VALUES
				(?, '2026-11-28T00:00:00Z', 'join', '시작 보상', 1000, 1000, 'join'),
				(?, '2026-12-01T00:00:00Z', 'pick', '예측 · 아스널 vs 첼시', ?, ?, NULL),
				(?, '2026-12-01T00:00:01Z', 'pick', '시즌 특별 예측 · 아스널 우승', ?, ?, NULL)
				""", id, id, -matchStake, 1000 - matchStake, id, -seasonStake, balance);
		jdbc.update("""
				INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, picked_at)
				VALUES (?, 990901, 'HOME', ?, 2.27, '2026-12-01T00:00:00Z')
				""", id, matchStake);
		jdbc.update("""
				INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, picked_at)
				VALUES (?, 2026, 57, '아스널', ?, 2.38, '2026-12-01T00:00:01Z')
				""", id, seasonStake);
		return id;
	}

	private static List<Map<String, Object>> rows(JdbcTemplate jdbc) {
		return jdbc.queryForList("""
				SELECT 'pick' AS kind, profile_id, match_id AS ref, choice, stake, multiplier, status, payout FROM game_picks
				UNION ALL
				SELECT 'season', profile_id, team_id, name, stake, multiplier, status, NULL FROM game_season_picks
				UNION ALL
				SELECT 'profile', profile_id, NULL, nickname, balance, NULL, NULL, profit FROM game_profiles
				ORDER BY 1, 2, 3
				""");
	}

	private static String check(JdbcTemplate jdbc, String name) {
		return jdbc.queryForObject("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = ?", String.class,
				name);
	}

	private static int schemaVersion(JdbcTemplate jdbc) {
		return jdbc.queryForObject("SELECT max(version::int) FROM flyway_schema_history WHERE success", Integer.class);
	}

	/** 잔액 = 거래 내역 delta 합 = 마지막 balance_after */
	private static void assertLedgerMatchesBalance(JdbcTemplate jdbc) {
		assertThat(jdbc.queryForList("""
				SELECT p.nickname FROM game_profiles p
				WHERE p.balance <> (SELECT coalesce(sum(delta), 0) FROM game_ledger l WHERE l.profile_id = p.profile_id)
				   OR p.balance <> (SELECT balance_after FROM game_ledger l WHERE l.profile_id = p.profile_id
				                    ORDER BY entry_id DESC LIMIT 1)
				""", String.class)).as("balance = ledger sum = last balance_after").isEmpty();
	}

	@Test
	void picksSavedUnderTheOldRulesStayAsTheyAreAndTheWiderRangeFits() {
		JdbcTemplate jdbc = databaseAtV19("old_stakes");
		long a = profile(jdbc, "옛칩", 50, 100);
		long b = profile(jdbc, "옛범위", 250, 300);
		profile(jdbc, "옛최대", 500, 500);
		// 정산된 옛 예측(500P 적중)도 그대로
		jdbc.update("""
				INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, status, payout, picked_at, settled_at)
				VALUES (?, 990902, 'AWAY', 500, 2.10, 'won', 1050, '2026-12-05T00:00:00Z', '2026-12-06T17:00:00Z')
				""", b);
		List<Map<String, Object>> before = rows(jdbc);
		// V19까지는 옛 규칙: 경기 510, 시즌 10은 DB가 받지 않는다
		assertThatThrownBy(() -> jdbc.update("UPDATE game_picks SET stake = 510 WHERE profile_id = ? AND match_id = 990901", a))
			.isInstanceOf(DataIntegrityViolationException.class);
		assertThatThrownBy(() -> jdbc.update("UPDATE game_season_picks SET stake = 10 WHERE profile_id = ?", a))
			.isInstanceOf(DataIntegrityViolationException.class);

		MigrateResult result = flyway("old_stakes", "20").migrate();
		assertThat(result.migrationsExecuted).isOne();
		assertThat(schemaVersion(jdbc)).isEqualTo(20);
		// 행·잔액·순이익이 하나도 바뀌지 않는다
		assertThat(rows(jdbc)).isEqualTo(before);
		assertLedgerMatchesBalance(jdbc);
		assertThat(check(jdbc, "game_picks_stake_check")).contains("50000").contains("(stake % 10) = 0");
		assertThat(check(jdbc, "game_season_picks_stake_check")).contains("50000").contains("(stake % 10) = 0");

		// 새 범위: 두 표 모두 10~50,000의 10 단위
		jdbc.update("UPDATE game_picks SET stake = 50000 WHERE profile_id = ? AND match_id = 990901", a);
		jdbc.update("UPDATE game_season_picks SET stake = 10 WHERE profile_id = ?", a);
		jdbc.update("UPDATE game_season_picks SET stake = 50000 WHERE profile_id = ?", b);
		for (int stake : new int[] { 5, 15, 50_010 }) {
			assertThatThrownBy(() -> jdbc.update("UPDATE game_picks SET stake = ? WHERE profile_id = ?", stake, a))
				.as("match " + stake).isInstanceOf(DataIntegrityViolationException.class);
			assertThatThrownBy(() -> jdbc.update("UPDATE game_season_picks SET stake = ? WHERE profile_id = ?", stake, a))
				.as("season " + stake).isInstanceOf(DataIntegrityViolationException.class);
		}
		assertThat(flyway("old_stakes", "20").migrate().migrationsExecuted).isZero();
	}

	@Test
	void aLockOnSeasonPicksHeldTooLongMakesV20TimeOutAndBothOldRulesStay() throws Exception {
		// 옛 서버의 트랜잭션이 game_season_picks를 쥐고 있으면: V20은 game_picks를 바꾼 뒤 시즌 표에서 3초 기다리다 실패하고, 파일
		// 전체가 되돌아가 두 표 모두 옛 CHECK 그대로다. 잠금이 풀린 뒤 다시 하면(다음 시작) 적용된다
		JdbcTemplate jdbc = databaseAtV19("v20_lock_timeout");
		profile(jdbc, "옛칩", 50, 100);
		long elapsed;
		Throwable failure = null;
		ExecutorService one = Executors.newSingleThreadExecutor();
		try (Connection holder = DriverManager.getConnection(url("v20_lock_timeout"), pg.getUsername(), pg.getPassword())) {
			holder.setAutoCommit(false);
			try (PreparedStatement read = holder.prepareStatement("SELECT count(*) FROM game_season_picks")) {
				read.executeQuery().close();
			}
			long started = System.nanoTime();
			Future<MigrateResult> run = one.submit(() -> flyway("v20_lock_timeout", "20").migrate());
			try {
				run.get(60, TimeUnit.SECONDS);
			}
			catch (ExecutionException ex) {
				failure = ex.getCause();
			}
			catch (TimeoutException ex) {
				holder.rollback();
				run.get(60, TimeUnit.SECONDS);
				throw new AssertionError("V20 waited over 60 s for game_season_picks (no lock_timeout?)");
			}
			elapsed = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
			holder.rollback();
		}
		finally {
			one.shutdownNow();
		}
		assertThat(failure).as("V20 should fail on the held table lock").isInstanceOf(FlywayException.class)
			.hasMessageContaining("55P03");
		assertThat(elapsed).as("waited about lock_timeout 3s").isBetween(2_500L, 9_000L);
		assertThat(schemaVersion(jdbc)).isEqualTo(19);
		assertThat(check(jdbc, "game_picks_stake_check")).contains("500").doesNotContain("50000");
		assertThat(check(jdbc, "game_season_picks_stake_check")).contains("ARRAY[100, 300, 500, 1000]");

		assertThat(flyway("v20_lock_timeout", "20").migrate().migrationsExecuted).isOne();
		assertThat(schemaVersion(jdbc)).isEqualTo(20);
		assertThat(check(jdbc, "game_season_picks_stake_check")).contains("50000");
		assertLedgerMatchesBalance(jdbc);
	}

}
