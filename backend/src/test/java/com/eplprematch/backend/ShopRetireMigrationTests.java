package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.List;
import java.util.Map;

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

// 12-09 치장 V19(목록에서 빠진 e-hex·t-over를 산 값으로 환불하고 보유 행을 지운다)를 옛 데이터 위에서 본다: V18까지 적용한 DB에
// 앱이 쓰던 모양 그대로(구매 거래 내역 + 보유 행) 넣고 V19를 돌린다. GameRuleChangeMigrationTests(V13)와 같은 틀
class ShopRetireMigrationTests {

	private static final String HEX_REFUND = "치장 판매 종료로 환불 · 육각 휘장";

	private static final String OVER_REFUND = "치장 판매 종료로 환불 · 오버 2.5 장인";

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

	/** 새 데이터베이스를 만들고 V18까지 적용 → 그 DB의 JdbcTemplate */
	private static JdbcTemplate databaseAtV18(String db) {
		new JdbcTemplate(new DriverManagerDataSource(pg.getJdbcUrl(), pg.getUsername(), pg.getPassword()))
			.execute("CREATE DATABASE " + db);
		MigrateResult result = flyway(db, "18").migrate();
		assertThat(result.targetSchemaVersion).isEqualTo("18");
		return new JdbcTemplate(new DriverManagerDataSource(url(db), pg.getUsername(), pg.getPassword()));
	}

	/** 이 테스트의 '끝까지 적용' */
	private static MigrateResult migrateToV19(String db) {
		return flyway(db, "19").migrate();
	}

	/** 시작 1,000P(join)만 있는 프로필 */
	private static long profile(JdbcTemplate jdbc, String nickname) {
		long id = jdbc.queryForObject("""
				INSERT INTO game_profiles (nickname, nickname_key, agree_age, agree_terms, agree_alerts, recovery_hash, balance,
				                           created_at)
				VALUES (?, lower(?), true, true, false, sha256(convert_to(?, 'UTF8')), 1000, '2026-11-28T00:00:00Z')
				RETURNING profile_id
				""", Long.class, nickname, nickname, nickname);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				VALUES (?, '2026-11-28T00:00:00Z', 'join', '시작 보상', 1000, 1000, 'join')
				""", id);
		return id;
	}

	/** 12-09 전 서버가 사던 모양 그대로: 잔액 − paid, 거래 내역 '꾸미기 상점 · 이름 구매'(ref_key NULL), 보유 행 */
	private static void bought(JdbcTemplate jdbc, long id, String itemId, String category, String name, int paid,
			boolean equipped) {
		purchaseRow(jdbc, id, name, paid);
		ownedRow(jdbc, id, itemId, category, equipped);
	}

	private static void purchaseRow(JdbcTemplate jdbc, long id, String name, int paid) {
		int balance = jdbc.queryForObject("UPDATE game_profiles SET balance = balance - ? WHERE profile_id = ? RETURNING balance",
				Integer.class, paid, id);
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				VALUES (?, '2026-11-29T00:00:00Z', 'shop', ?, ?, ?, NULL)
				""", id, "꾸미기 상점 · " + name + " 구매", -paid, balance);
	}

	private static void ownedRow(JdbcTemplate jdbc, long id, String itemId, String category, boolean equipped) {
		jdbc.update("""
				INSERT INTO game_owned_items (profile_id, item_id, category, equipped, acquired_at)
				VALUES (?, ?, ?, ?, '2026-11-29T00:00:00Z')
				""", id, itemId, category, equipped);
	}

	private static int balance(JdbcTemplate jdbc, long id) {
		return jdbc.queryForObject("SELECT balance FROM game_profiles WHERE profile_id = ?", Integer.class, id);
	}

	private static List<String> owned(JdbcTemplate jdbc) {
		return jdbc.queryForList("SELECT profile_id || ' ' || item_id || ' ' || equipped FROM game_owned_items "
				+ "ORDER BY profile_id, item_id", String.class);
	}

	private static List<Map<String, Object>> refunds(JdbcTemplate jdbc) {
		return jdbc.queryForList("""
				SELECT profile_id, type, text, delta, balance_after, ref_key FROM game_ledger WHERE ref_key LIKE 'retire:%'
				ORDER BY entry_id
				""");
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
	void retiredItemsAreRefundedAtThePricePaidAndTheirRowsGoEquippedOrNot() {
		JdbcTemplate jdbc = databaseAtV18("retire_refund");
		// 보유 + 장착: 육각 휘장(200P)을 끼고 있다. 실버 링도 끼고 있다(그대로 남아야 한다)
		long hexOn = profile(jdbc, "육각장착");
		bought(jdbc, hexOn, "f-silver", "frame", "실버 링", 300, true);
		bought(jdbc, hexOn, "e-hex", "emblem", "육각 휘장", 200, true);
		// 보유만: 오버 2.5 장인을 가졌지만 안 낀다. 실제 구매가 180P(카탈로그 400P와 다르다 → 내역 기준인지)
		long overOnly = profile(jdbc, "오버보유");
		bought(jdbc, overOnly, "t-over", "title", "오버 2.5 장인", 180, false);
		// 둘 다: 육각 휘장은 안 끼고 오버 2.5 장인은 낀다 → 환불 두 줄이 차례로
		long both = profile(jdbc, "둘다");
		bought(jdbc, both, "e-hex", "emblem", "육각 휘장", 200, false);
		bought(jdbc, both, "t-over", "title", "오버 2.5 장인", 400, true);
		// 미보유: 다른 아이템만 (그대로)
		long other = profile(jdbc, "다른것");
		bought(jdbc, other, "n-blue", "name", "블루 닉네임", 250, true);
		long nothing = profile(jdbc, "빈손");

		MigrateResult result = migrateToV19("retire_refund");
		assertThat(result.success).isTrue();
		assertThat(result.migrationsExecuted).isOne();
		assertThat(schemaVersion(jdbc)).isEqualTo(19);

		// 산 값만큼 돌려받는다(카탈로그 가격이 아니라 거래 내역의 실제 구매가)
		assertThat(balance(jdbc, hexOn)).isEqualTo(1000 - 300);
		assertThat(balance(jdbc, overOnly)).isEqualTo(1000);
		assertThat(balance(jdbc, both)).isEqualTo(1000);
		assertThat(balance(jdbc, other)).isEqualTo(750);
		assertThat(balance(jdbc, nothing)).isEqualTo(1000);
		List<Map<String, Object>> refunds = refunds(jdbc);
		assertThat(refunds).extracting((r) -> ((Number) r.get("profile_id")).longValue())
			.containsExactly(hexOn, both, overOnly, both);
		assertThat(refunds).extracting((r) -> r.get("type")).containsOnly("refund");
		assertThat(refunds).extracting((r) -> r.get("text")).containsExactly(HEX_REFUND, HEX_REFUND, OVER_REFUND, OVER_REFUND);
		assertThat(refunds).extracting((r) -> r.get("ref_key"))
			.containsExactly("retire:e-hex", "retire:e-hex", "retire:t-over", "retire:t-over");
		assertThat(refunds).extracting((r) -> r.get("delta")).containsExactly(200, 200, 180, 400);
		// 둘 다 가진 사람: 400 → 600(육각) → 1000(오버). balance_after가 차례로 쌓인다
		assertThat(refunds).extracting((r) -> r.get("balance_after")).containsExactly(700, 600, 1000, 1000);
		assertLedgerMatchesBalance(jdbc);
		// 두 아이템의 행은 장착 여부와 상관없이 없어지고(그 분류는 장착 없음), 다른 아이템·장착은 그대로
		assertThat(owned(jdbc)).containsExactly(hexOn + " f-silver true", other + " n-blue true");
		// 순이익은 상점과 상관없다
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_profiles WHERE profit <> 0", Integer.class)).isZero();

		// 다시 migrate해도 할 일이 없다
		assertThat(migrateToV19("retire_refund").migrationsExecuted).isZero();
		assertThat(balance(jdbc, both)).isEqualTo(1000);
		// 한 프로필에 같은 환불 키는 두 번 못 들어간다
		assertThatThrownBy(() -> jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				VALUES (?, now(), 'refund', 'x', 200, 1200, 'retire:e-hex')
				""", both)).isInstanceOf(DuplicateKeyException.class);
		// 이제 두 아이템은 아무도 가질 수 없다(교체 중 옛 서버의 구매도)
		assertThatThrownBy(() -> ownedRow(jdbc, nothing, "e-hex", "emblem", false))
			.isInstanceOf(DataIntegrityViolationException.class);
		assertThatThrownBy(() -> ownedRow(jdbc, nothing, "t-over", "title", true))
			.isInstanceOf(DataIntegrityViolationException.class);
		ownedRow(jdbc, nothing, "e-shield", "emblem", true);
	}

	@Test
	void anOwnedRetiredItemWithoutItsPurchaseStopsV19AndNothingChanges() {
		// 앱으로는 생길 수 없지만(구매와 보유 행은 한 트랜잭션), 생기면 조용히 0P로 지우지 않고 V19 전체가 되돌아간다
		JdbcTemplate jdbc = databaseAtV18("retire_no_purchase");
		long paid = profile(jdbc, "제대로산");
		bought(jdbc, paid, "e-hex", "emblem", "육각 휘장", 200, true);
		long odd = profile(jdbc, "내역없음");
		ownedRow(jdbc, odd, "t-over", "title", true);

		assertThatThrownBy(() -> migrateToV19("retire_no_purchase")).isInstanceOf(FlywayException.class)
			.hasMessageContaining("game_owned_items_retired_check");
		assertThat(jdbc.queryForObject("SELECT count(*) FROM flyway_schema_history WHERE version = '19'", Integer.class))
			.isZero();
		assertThat(balance(jdbc, paid)).isEqualTo(800);
		assertThat(refunds(jdbc)).isEmpty();
		assertThat(owned(jdbc)).containsExactly(paid + " e-hex true", odd + " t-over true");
		assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void twoPurchasesOfOneRetiredItemStopV19AndNothingChanges() {
		// 이미 가진 것은 못 사므로 생길 수 없지만, 있으면 어느 값을 돌려줄지 고르지 않고 멈춘다
		JdbcTemplate jdbc = databaseAtV18("retire_two_purchases");
		long twice = profile(jdbc, "두번산");
		purchaseRow(jdbc, twice, "육각 휘장", 200);
		bought(jdbc, twice, "e-hex", "emblem", "육각 휘장", 200, false);

		assertThatThrownBy(() -> migrateToV19("retire_two_purchases")).isInstanceOf(FlywayException.class)
			.hasMessageContaining("more than one row");
		assertThat(jdbc.queryForObject("SELECT count(*) FROM flyway_schema_history WHERE version = '19'", Integer.class))
			.isZero();
		assertThat(balance(jdbc, twice)).isEqualTo(600);
		assertThat(refunds(jdbc)).isEmpty();
		assertThat(owned(jdbc)).containsExactly(twice + " e-hex false");
	}

}
