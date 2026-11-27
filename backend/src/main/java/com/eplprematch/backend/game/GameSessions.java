package com.eplprematch.backend.game;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Optional;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/**
 * 쿠키 epl_game ↔ game_sessions (토큰 SHA-256). 서버는 세션을 메모리에 두지 않아 어느 서버로 가도 이어진다(무상태).
 * <ul>
 * <li>쿠키가 없거나, DB에 그 세션이 없거나, 만료면 비로그인(쿠키를 지운다). DB 오류는 그대로 오류로 둔다(쿠키를 지우면 모두
 * 로그아웃된다)</li>
 * <li>사용 시각·만료·쿠키 갱신은 하루에 한 번만(요청마다 쓰지 않는다)</li>
 * <li>프로필당 세션은 최근 MAX_SESSIONS개까지(기기마다 하나)</li>
 * </ul>
 */
@Component
class GameSessions {

	static final int MAX_SESSIONS = 10;

	static final String PROFILE_REQUIRED = "profile required";

	private static final Duration TOUCH_EVERY = Duration.ofDays(1);

	private final JdbcTemplate jdbc;

	private final Clock clock;

	private final Duration ttl;

	GameSessions(JdbcTemplate jdbc, Clock gameClock, GameProperties props) {
		this.jdbc = jdbc;
		this.clock = gameClock;
		this.ttl = props.sessionTtl();
	}

	private record Row(long profileId, String nickname, Instant lastSeenAt, Instant expiresAt) {
	}

	Optional<GameUser> current(HttpServletRequest request, HttpServletResponse response) {
		String token = GameCookie.read(request);
		boolean hadCookie = token != null || hasCookieNamed(request);
		if (token == null) {
			if (hadCookie) {
				GameCookie.clear(response);
			}
			return Optional.empty();
		}
		byte[] hash = GameSecrets.tokenHash(token);
		Row row = jdbc.query("""
				SELECT s.profile_id, p.nickname, s.last_seen_at, s.expires_at
				FROM game_sessions s JOIN game_profiles p ON p.profile_id = s.profile_id WHERE s.token_hash = ?
				""", (rs) -> rs.next() ? new Row(rs.getLong(1), rs.getString(2), rs.getTimestamp(3).toInstant(),
				rs.getTimestamp(4).toInstant()) : null, (Object) hash);
		Instant now = clock.instant();
		if (row == null || !row.expiresAt().isAfter(now)) {
			if (row != null) {
				jdbc.update("DELETE FROM game_sessions WHERE token_hash = ?", (Object) hash);
			}
			GameCookie.clear(response);
			return Optional.empty();
		}
		if (Duration.between(row.lastSeenAt(), now).compareTo(TOUCH_EVERY) >= 0) {
			jdbc.update("UPDATE game_sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?", Account.at(now),
					Account.at(now.plus(ttl)), hash);
			GameCookie.set(response, token, ttl);
		}
		return Optional.of(new GameUser(row.profileId(), row.nickname(), hash));
	}

	GameUser require(HttpServletRequest request, HttpServletResponse response) {
		return current(request, response)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, PROFILE_REQUIRED));
	}

	/** 새 세션을 만들고 쿠키를 건다. 들고 온 쿠키의 세션(다른 프로필일 수도)은 지운다 */
	void issue(long profileId, HttpServletRequest request, HttpServletResponse response) {
		dropIncoming(request);
		String token = GameSecrets.newToken();
		Instant now = clock.instant();
		jdbc.update("""
				INSERT INTO game_sessions (token_hash, profile_id, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?)
				""", GameSecrets.tokenHash(token), profileId, Account.at(now), Account.at(now), Account.at(now.plus(ttl)));
		jdbc.update("""
				DELETE FROM game_sessions WHERE profile_id = ? AND token_hash NOT IN (
				    SELECT token_hash FROM game_sessions WHERE profile_id = ? ORDER BY created_at DESC, token_hash LIMIT ?)
				""", profileId, profileId, MAX_SESSIONS);
		GameCookie.set(response, token, ttl);
	}

	/** 로그아웃: 이 브라우저의 세션만 */
	void end(HttpServletRequest request, HttpServletResponse response) {
		dropIncoming(request);
		GameCookie.clear(response);
	}

	/** 복구 코드를 새로 받으면 지금 세션 밖의 세션은 모두 끊는다 */
	void dropOthers(GameUser user) {
		jdbc.update("DELETE FROM game_sessions WHERE profile_id = ? AND token_hash <> ?", user.profileId(),
				user.tokenHash());
	}

	private void dropIncoming(HttpServletRequest request) {
		String token = GameCookie.read(request);
		if (token != null) {
			jdbc.update("DELETE FROM game_sessions WHERE token_hash = ?", (Object) GameSecrets.tokenHash(token));
		}
	}

	private static boolean hasCookieNamed(HttpServletRequest request) {
		if (request.getCookies() == null) {
			return false;
		}
		for (var c : request.getCookies()) {
			if (GameCookie.NAME.equals(c.getName())) {
				return true;
			}
		}
		return false;
	}

}
