package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;

/** V11 게임 테이블의 제약(V12·V13·V18·V19에서 바뀐 것 포함): 코드가 틀려도 DB가 마지막으로 막는 것들 */
@GameTest
class GameSchemaTests {

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		jdbc.execute("TRUNCATE game_profiles CASCADE");
	}

	private long profile(String nickname, int balance) {
		return jdbc.queryForObject("""
				INSERT INTO game_profiles (nickname, nickname_key, agree_age, agree_terms, agree_alerts, recovery_hash, balance,
				                           created_at)
				VALUES (?, lower(?), true, true, false, sha256(convert_to(?, 'UTF8')), ?, now()) RETURNING profile_id
				""", Long.class, nickname, nickname, nickname, balance);
	}

	private void ledger(long profile, String type, int balanceAfter, String refKey) {
		jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				VALUES (?, now(), ?, 't', 0, ?, ?)
				""", profile, type, balanceAfter, refKey);
	}

	@Test
	void balanceNeverGoesBelowZero() {
		long p = profile("가나", 100);
		assertThatThrownBy(() -> jdbc.update("UPDATE game_profiles SET balance = balance - 101 WHERE profile_id = ?", p))
			.isInstanceOf(DataIntegrityViolationException.class);
		assertThatThrownBy(() -> profile("다라", -1)).isInstanceOf(DataIntegrityViolationException.class);
		assertThatThrownBy(() -> ledger(p, "pick", -1, null)).isInstanceOf(DataIntegrityViolationException.class);
	}

	@Test
	void nicknameKeyAndRecoveryHashAreUnique() {
		profile("Kane", 1000);
		assertThatThrownBy(() -> profile("kane", 1000)).isInstanceOf(DuplicateKeyException.class);
	}

	@Test
	void aOneTimeRefKeyGoesInOncePerProfileButNullManyTimes() {
		long a = profile("가나", 1000);
		long b = profile("다라", 1000);
		ledger(a, "checkin", 1050, "checkin:2026-11-27");
		assertThatThrownBy(() -> ledger(a, "checkin", 1100, "checkin:2026-11-27")).isInstanceOf(DuplicateKeyException.class);
		ledger(b, "checkin", 1050, "checkin:2026-11-27");
		ledger(a, "pick", 1000, null);
		ledger(a, "pick", 950, null);
		assertThatThrownBy(() -> ledger(a, "bonus", 950, null)).isInstanceOf(DataIntegrityViolationException.class);
	}

	@Test
	void onePickPerMatchWithAllowedValuesAndConsistentSettlement() {
		long p = profile("가나", 1000);
		String insert = """
				INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, picked_at) VALUES (?, ?, ?, ?, ?, now())
				""";
		jdbc.update(insert, p, 990005, "HOME", 100, 3.07);
		assertThatThrownBy(() -> jdbc.update(insert, p, 990005, "AWAY", 50, 2.21)).isInstanceOf(DuplicateKeyException.class);
		// 참여 포인트는 10~50,000의 10 단위 (V12 10~500 → V20)
		for (int stake : new int[] { 0, 5, 15, 75, 505, 49_995, 50_010, 60_000, -10 }) {
			assertThatThrownBy(() -> jdbc.update(insert, p, 990006, "HOME", stake, 2.27)).as("stake " + stake)
				.isInstanceOf(DataIntegrityViolationException.class);
		}
		assertThatThrownBy(() -> jdbc.update(insert, p, 990006, "home", 50, 2.27))
			.isInstanceOf(DataIntegrityViolationException.class);
		assertThatThrownBy(() -> jdbc.update(insert, p, 990006, "HOME", 50, 0))
			.isInstanceOf(DataIntegrityViolationException.class);
		// 정산된 예측은 지급액·정산 시각이 있어야 하고, 대기 예측은 없어야 한다
		assertThatThrownBy(() -> jdbc.update("UPDATE game_picks SET status = 'won' WHERE profile_id = ?", p))
			.isInstanceOf(DataIntegrityViolationException.class);
		jdbc.update("UPDATE game_picks SET status = 'won', payout = 307, settled_at = now() WHERE profile_id = ?", p);
		jdbc.update(insert, p, 990006, "HOME", 10, 2.27);
		jdbc.update(insert, p, 990007, "HOME", 510, 2.51);
		jdbc.update(insert, p, 990008, "HOME", 50_000, 3.28);
	}

	@Test
	void seasonPickStakeIsTheSameRangeAsMatchPicks() {
		// V20: 시즌 예측도 10~50,000의 10 단위 (전에는 100·300·500·1000만)
		String insert = """
				INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, picked_at)
				VALUES (?, 2026, 57, '아스널', ?, 2.38, now())
				""";
		for (int stake : new int[] { 0, 5, 15, 75, 50_010, 60_000, -10 }) {
			long p = profile("거절" + stake, 1000);
			assertThatThrownBy(() -> jdbc.update(insert, p, stake)).as("stake " + stake)
				.isInstanceOf(DataIntegrityViolationException.class);
		}
		int i = 0;
		for (int stake : new int[] { 10, 20, 100, 1000, 1010, 50_000 }) {
			jdbc.update(insert, profile("허용" + i++, 1000), stake);
		}
		assertThat(jdbc.queryForList("SELECT stake FROM game_season_picks ORDER BY stake", Integer.class))
			.containsExactly(10, 20, 100, 1000, 1010, 50_000);
	}

	@Test
	void oneEquippedItemPerCategoryAndProfileDeleteTakesEverything() {
		long p = profile("가나", 1000);
		String insert = """
				INSERT INTO game_owned_items (profile_id, item_id, category, equipped, acquired_at) VALUES (?, ?, ?, ?, now())
				""";
		jdbc.update(insert, p, "f-silver", "frame", true);
		jdbc.update(insert, p, "f-blue", "frame", false);
		assertThatThrownBy(() -> jdbc.update(insert, p, "f-gold", "frame", true)).isInstanceOf(DuplicateKeyException.class);
		jdbc.update(insert, p, "e-shield", "emblem", true);
		// 12-09 목록에서 빠진 두 아이템은 V19 뒤로 아무도 가질 수 없다
		assertThatThrownBy(() -> jdbc.update(insert, p, "e-hex", "emblem", false))
			.isInstanceOf(DataIntegrityViolationException.class);
		assertThatThrownBy(() -> jdbc.update(insert, p, "t-over", "title", false))
			.isInstanceOf(DataIntegrityViolationException.class);
		ledger(p, "join", 1000, "join");
		jdbc.update("INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, picked_at) "
				+ "VALUES (?, 990005, 'HOME', 100, 3.07, now())", p);
		jdbc.update("INSERT INTO game_sessions (token_hash, profile_id, created_at, last_seen_at, expires_at) "
				+ "VALUES (sha256('x'), ?, now(), now(), now() + interval '90 days')", p);
		jdbc.update("DELETE FROM game_profiles WHERE profile_id = ?", p);
		for (String table : new String[] { "game_owned_items", "game_ledger", "game_picks", "game_sessions" }) {
			assertThat(jdbc.queryForObject("SELECT count(*) FROM " + table, Integer.class)).as(table).isZero();
		}
	}

	@Test
	void ownedItemCategoryIsOneOfTheFiveShopCategories() {
		// V18: 프로필 배경 bg가 더해졌다(ShopCatalog.CATEGORIES와 같다)
		long p = profile("가나", 1000);
		String insert = """
				INSERT INTO game_owned_items (profile_id, item_id, category, equipped, acquired_at) VALUES (?, ?, ?, true, now())
				""";
		for (String category : ShopCatalog.CATEGORIES) {
			jdbc.update(insert, p, "x-" + category, category);
		}
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_owned_items WHERE category = 'bg'", Integer.class)).isOne();
		assertThatThrownBy(() -> jdbc.update(insert, p, "x-hat", "hat")).isInstanceOf(DataIntegrityViolationException.class);
		assertThatThrownBy(() -> jdbc.update(insert, p, "x-bgx", "BG")).isInstanceOf(DataIntegrityViolationException.class);
	}

}
