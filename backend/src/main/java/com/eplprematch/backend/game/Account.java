package com.eplprematch.backend.game;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.Clock;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;

/**
 * 트랜잭션 안에서 잠근 프로필 하나의 포인트. 잔액은 거래 내역을 한 줄씩 쓰면서 바꾸고, 끝에 save()로 프로필 행에 한 번 쓴다.
 * <ul>
 * <li>add: 거래 내역 한 줄(balance_after 포함). ref_key가 있으면 같은 프로필에 한 번만 들어간다(이미 있으면 false, 잔액 그대로)</li>
 * <li>잔액이 0 밑으로 갈 일은 호출하는 쪽이 먼저 막는다. 그래도 가면 409(DB CHECK가 마지막 방어선)</li>
 * </ul>
 */
final class Account {

	static final String INSUFFICIENT = "balance: insufficient";

	final long id;

	final String nickname;

	final Instant now;

	int balance;

	int profit;

	Instant firstPickAt;

	private final JdbcTemplate jdbc;

	private boolean dirty;

	private Account(JdbcTemplate jdbc, long id, String nickname, int balance, int profit, Instant firstPickAt, Instant now) {
		this.jdbc = jdbc;
		this.id = id;
		this.nickname = nickname;
		this.balance = balance;
		this.profit = profit;
		this.firstPickAt = firstPickAt;
		this.now = now;
	}

	/**
	 * 프로필 행을 잠근다(트랜잭션 안). 없으면(그 사이 삭제) 401. now는 <b>잠금을 얻은 뒤</b>의 시각이다(리뷰 ⑦): 잠금을 기다린 동안
	 * 킥오프·시즌 마감이 지났으면 그 시각으로 판단한다
	 */
	static Account lock(JdbcTemplate jdbc, long profileId, Clock clock) {
		GameTx.requireTransaction();
		return jdbc.query("""
				SELECT profile_id, nickname, balance, profit, first_pick_at FROM game_profiles WHERE profile_id = ?
				FOR NO KEY UPDATE
				""", (rs) -> {
			if (!rs.next()) {
				throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "profile required");
			}
			return of(jdbc, rs, clock.instant());
		}, profileId);
	}

	/** 사용 중인 다른 요청이 잠갔으면 건너뛴다(전체 정산용). 없거나 잠겨 있으면 null. now는 잠근 뒤의 시각 */
	static Account tryLock(JdbcTemplate jdbc, long profileId, Clock clock) {
		GameTx.requireTransaction();
		return jdbc.query("""
				SELECT profile_id, nickname, balance, profit, first_pick_at FROM game_profiles WHERE profile_id = ?
				FOR NO KEY UPDATE SKIP LOCKED
				""", (rs) -> rs.next() ? of(jdbc, rs, clock.instant()) : null, profileId);
	}

	private static Account of(JdbcTemplate jdbc, ResultSet rs, Instant now) throws SQLException {
		Timestamp first = rs.getTimestamp("first_pick_at");
		return new Account(jdbc, rs.getLong("profile_id"), rs.getString("nickname"), rs.getInt("balance"), rs.getInt("profit"),
				(first == null) ? null : first.toInstant(), now);
	}

	boolean add(String type, String text, int delta, String refKey) {
		int after = balance + delta;
		if (after < 0) {
			throw new ResponseStatusException(HttpStatus.CONFLICT, INSUFFICIENT);
		}
		int rows = jdbc.update("""
				INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
				VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (profile_id, ref_key) DO NOTHING
				""", id, at(now), type, text, delta, after, refKey);
		if (rows == 0) {
			return false;
		}
		balance = after;
		dirty = true;
		return true;
	}

	void addProfit(int delta) {
		profit += delta;
		dirty = true;
	}

	void markFirstPick() {
		if (firstPickAt == null) {
			firstPickAt = now;
			dirty = true;
		}
	}

	boolean hasRef(String refKey) {
		return Boolean.TRUE.equals(jdbc.queryForObject(
				"SELECT EXISTS (SELECT 1 FROM game_ledger WHERE profile_id = ? AND ref_key = ?)", Boolean.class, id, refKey));
	}

	void save() {
		if (dirty) {
			jdbc.update("UPDATE game_profiles SET balance = ?, profit = ?, first_pick_at = ? WHERE profile_id = ?", balance,
					profit, (firstPickAt == null) ? null : at(firstPickAt), id);
			dirty = false;
		}
	}

	static OffsetDateTime at(Instant instant) {
		return OffsetDateTime.ofInstant(instant, ZoneOffset.UTC);
	}

}
