package com.eplprematch.backend.game;

import java.time.Clock;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.JsonNode;

import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 닉네임 프로필 (C2). 비밀번호·이메일 없음. 만들면 시작 보상 1,000P(거래 내역 join).
 * 400·409 문구는 C1(frontend/src/api/local/game.js)과 같다: 프론트가 detail로 분기한다.
 */
@Service
class ProfileService {

	static final int SIGNUP_BONUS = 1000;

	static final String NICKNAME_INVALID = "nickname: " + Nicknames.MIN + "-" + Nicknames.MAX + " chars";

	static final String NICKNAME_TAKEN = "nickname: taken";

	private final JdbcTemplate jdbc;

	private final GameTx tx;

	private final TeamDirectory teams;

	private final Clock clock;

	ProfileService(JdbcTemplate jdbc, GameTx tx, TeamDirectory teams, Clock gameClock) {
		this.jdbc = jdbc;
		this.tx = tx;
		this.teams = teams;
		this.clock = gameClock;
	}

	record Created(long profileId, String recoveryCode) {
	}

	/** 검사 순서(C1): 닉네임 400 → 동의 400 → 팀 400 → 중복·예약 409 */
	Created create(JsonNode body, boolean loadTest) {
		String nickname = Nicknames.clean(text(body, "nickname"));
		if (!Nicknames.valid(nickname)) {
			throw bad(NICKNAME_INVALID);
		}
		JsonNode agreements = (body == null) ? null : body.get("agreements");
		if (!isTrue(agreements, "age") || !isTrue(agreements, "terms")) {
			throw bad("agreements: required items missing");
		}
		Integer teamId = teamId(body);
		if (Nicknames.reserved(nickname, loadTest)) {
			throw conflict(NICKNAME_TAKEN);
		}
		String code = GameSecrets.newRecoveryCode();
		byte[] recoveryHash = GameSecrets.recoveryHash(GameSecrets.normalizeRecoveryCode(code).orElseThrow());
		Instant now = clock.instant();
		try {
			long id = tx.run(() -> {
				Long profileId = jdbc.queryForObject("""
						INSERT INTO game_profiles (nickname, nickname_key, team_id, agree_age, agree_terms, agree_alerts,
						                           recovery_hash, balance, load_test, created_at)
						VALUES (?, ?, ?, true, true, ?, ?, 0, ?, ?) RETURNING profile_id
						""", Long.class, nickname, Nicknames.key(nickname), teamId, isTrue(agreements, "alerts"),
						recoveryHash, loadTest && Nicknames.isLoadTest(nickname), Account.at(now));
				Account account = Account.lock(jdbc, profileId, now);
				account.add("join", "시작 보상", SIGNUP_BONUS, "join");
				account.save();
				return profileId;
			});
			return new Created(id, code);
		}
		catch (DuplicateKeyException ex) {
			throw conflict(NICKNAME_TAKEN);
		}
	}

	boolean nicknameAvailable(String nickname) {
		if (!Nicknames.valid(nickname) || Nicknames.reserved(nickname, false)) {
			return false;
		}
		return !Boolean.TRUE.equals(jdbc.queryForObject(
				"SELECT EXISTS (SELECT 1 FROM game_profiles WHERE nickname_key = ?)", Boolean.class, Nicknames.key(nickname)));
	}

	/** 복구 코드 → 프로필 id. 형식이 아니면 400, 맞는 프로필이 없으면 404 */
	long restore(JsonNode body) {
		String code = GameSecrets.normalizeRecoveryCode(text(body, "recoveryCode"))
			.orElseThrow(() -> bad("recoveryCode: 16 characters like XXXX-XXXX-XXXX-XXXX"));
		Long id = jdbc.query("SELECT profile_id FROM game_profiles WHERE recovery_hash = ?",
				(rs) -> rs.next() ? rs.getLong(1) : null, (Object) GameSecrets.recoveryHash(code));
		if (id == null) {
			throw new ResponseStatusException(HttpStatus.NOT_FOUND, "profile not found");
		}
		return id;
	}

	/** 복구 코드를 새로 만든다(옛 코드는 더 쓸 수 없다) */
	String rotateRecoveryCode(long profileId) {
		String code = GameSecrets.newRecoveryCode();
		jdbc.update("UPDATE game_profiles SET recovery_hash = ? WHERE profile_id = ?",
				GameSecrets.recoveryHash(GameSecrets.normalizeRecoveryCode(code).orElseThrow()), profileId);
		return code;
	}

	/** 프로필과 그 기록(세션·거래 내역·예측·아이템)을 모두 지운다. 다른 쓰기와 같은 순서로 프로필 행을 먼저 잠근다 */
	void delete(long profileId) {
		tx.run(() -> {
			Account.lock(jdbc, profileId, clock.instant());
			jdbc.update("DELETE FROM game_profiles WHERE profile_id = ?", profileId);
			return null;
		});
	}

	Me me(long profileId) {
		return jdbc.query("SELECT nickname, team_id, created_at, profit FROM game_profiles WHERE profile_id = ?", (rs) -> {
			if (!rs.next()) {
				throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, GameSessions.PROFILE_REQUIRED);
			}
			Integer teamId = (Integer) rs.getObject("team_id");
			TeamSummary team = (teamId == null) ? null : teams.byId().get(teamId);
			return new Me(rs.getString("nickname"), false, teamId, team, rs.getTimestamp("created_at").toInstant(),
					Me.STORAGE, ShopCatalog.equippedItems(equipped(profileId)), stats(profileId, rs.getInt("profit")));
		}, profileId);
	}

	int balance(long profileId) {
		return jdbc.queryForObject("SELECT balance FROM game_profiles WHERE profile_id = ?", Integer.class, profileId);
	}

	/** 분류 → 장착한 아이템 id */
	Map<String, String> equipped(long profileId) {
		Map<String, String> out = new HashMap<>();
		jdbc.query("SELECT category, item_id FROM game_owned_items WHERE profile_id = ? AND equipped",
				(rs) -> {
					out.put(rs.getString(1), rs.getString(2));
				}, profileId);
		return out;
	}

	private Me.Stats stats(long profileId, int profit) {
		return jdbc.queryForObject("""
				SELECT count(*), count(*) FILTER (WHERE status = 'won'), count(*) FILTER (WHERE status <> 'pending'),
				       max(multiplier) FILTER (WHERE status = 'won')
				FROM game_picks WHERE profile_id = ?
				""", (rs, n) -> new Me.Stats(rs.getInt(1), rs.getInt(2), rs.getInt(3), rs.getBigDecimal(4), profit),
				profileId);
	}

	/** C1 String(body?.x ?? ''): 없거나 null이면 "" */
	static String text(JsonNode body, String field) {
		JsonNode n = (body == null) ? null : body.get(field);
		return (n == null || n.isNull()) ? "" : n.asString();
	}

	private static boolean isTrue(JsonNode node, String field) {
		JsonNode n = (node == null) ? null : node.get(field);
		return n != null && n.isBoolean() && n.booleanValue();
	}

	/** C1: teamId가 비었으면(null·""·0) 응원 팀 없음. 숫자나 숫자 문자열("57", select 값)이고 있는 팀이어야 한다 */
	private Integer teamId(JsonNode body) {
		JsonNode n = (body == null) ? null : body.get("teamId");
		if (n == null || n.isNull() || (n.isString() && n.stringValue().isEmpty()) || (n.isNumber() && n.intValue() == 0)) {
			return null;
		}
		Integer id = null;
		if (n.isIntegralNumber() && n.canConvertToInt()) {
			id = n.intValue();
		}
		else if (n.isString() && n.stringValue().matches("[1-9][0-9]{0,8}")) {
			id = Integer.valueOf(n.stringValue());
		}
		if (id == null || !teams.byId().containsKey(id)) {
			throw bad("teamId: invalid");
		}
		return id;
	}

	static ResponseStatusException bad(String detail) {
		return new ResponseStatusException(HttpStatus.BAD_REQUEST, detail);
	}

	static ResponseStatusException conflict(String detail) {
		return new ResponseStatusException(HttpStatus.CONFLICT, detail);
	}

}
