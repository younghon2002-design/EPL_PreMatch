package com.eplprematch.backend.game;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.match.RewardMultiplier;

/**
 * 보유 포인트 (C1 /api/me/wallet·/api/me/check-in과 같은 규칙).
 * <ul>
 * <li>출석: KST 날짜마다 한 번 +50P (ref_key checkin:날짜, 동시에 눌러도 한 번)</li>
 * <li>주간 기본 지급은 Upkeep (읽기·쓰기 앞에 계산)</li>
 * </ul>
 */
@Service
class WalletService {

	static final int CHECKIN_BONUS = 50;

	static final int HISTORY_SIZE = 50;

	private final JdbcTemplate jdbc;

	private final GameTx tx;

	private final Clock clock;

	private final Upkeep upkeep;

	WalletService(JdbcTemplate jdbc, GameTx tx, Clock gameClock, Upkeep upkeep) {
		this.jdbc = jdbc;
		this.tx = tx;
		this.clock = gameClock;
		this.upkeep = upkeep;
	}

	record Entry(Instant at, String type, String text, int delta, int balance) {
	}

	record Wallet(int balance, int inPlay, int potential, int profit, boolean checkedInToday, List<Entry> history) {
	}

	static String checkinKey(Instant now) {
		return "checkin:" + KstCalendar.day(now);
	}

	Wallet view(long profileId) {
		Instant now = clock.instant();
		int[] sums = { 0, 0 };
		jdbc.query("""
				SELECT stake, multiplier FROM game_picks WHERE profile_id = ? AND status = 'pending'
				UNION ALL
				SELECT stake, multiplier FROM game_season_picks WHERE profile_id = ? AND status = 'pending'
				""", (rs) -> {
			int stake = rs.getInt(1);
			BigDecimal m = rs.getBigDecimal(2);
			sums[0] += stake;
			sums[1] += RewardMultiplier.payout(stake, m);
		}, profileId, profileId);
		List<Entry> history = jdbc.query("""
				SELECT created_at, type, text, delta, balance_after FROM game_ledger WHERE profile_id = ?
				ORDER BY entry_id DESC LIMIT ?
				""", (rs, n) -> new Entry(rs.getTimestamp(1).toInstant(), rs.getString(2), rs.getString(3), rs.getInt(4),
				rs.getInt(5)), profileId, HISTORY_SIZE);
		return jdbc.queryForObject("""
				SELECT balance, profit,
				       EXISTS (SELECT 1 FROM game_ledger l WHERE l.profile_id = p.profile_id AND l.ref_key = ?)
				FROM game_profiles p WHERE profile_id = ?
				""", (rs, n) -> new Wallet(rs.getInt(1), sums[0], sums[1], rs.getInt(2), rs.getBoolean(3), history),
				checkinKey(now), profileId);
	}

	/** 출석: 하루 한 번 +50P → 잔액. 오늘 이미 했으면 409 */
	int checkIn(long profileId) {
		Instant now = clock.instant();
		return tx.run(() -> {
			Account account = Account.lock(jdbc, profileId, now);
			upkeep.locked(account);
			if (!account.add("checkin", "출석 보상", CHECKIN_BONUS, checkinKey(now))) {
				throw new ResponseStatusException(HttpStatus.CONFLICT, "check-in: already today");
			}
			account.save();
			return account.balance;
		});
	}

}
