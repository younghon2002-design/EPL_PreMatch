package com.eplprematch.backend.game;

import java.util.Map;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import tools.jackson.databind.JsonNode;

/**
 * 프로필 API (C2, C1과 같은 주소·모양). 토큰은 쿠키(epl_game)로만 오가고 응답 본문에는 없다.
 * <ul>
 * <li>POST /api/profile → me + recoveryCode(한 번만). 403 → 429(IP) → 400 닉네임·동의·팀 → 409 nickname: taken</li>
 * <li>GET /api/profile → me / 401 profile required</li>
 * <li>GET /api/profile/nicknames/check?nickname= → {nickname, available}</li>
 * <li>POST /api/profile/logout → {} (이 브라우저의 세션만 끝)</li>
 * <li>POST /api/profile/restore {recoveryCode} → me (다른 기기에서 이어서). 403 → 429(IP) → 400 형식 → 404</li>
 * <li>POST /api/profile/recovery-code → {recoveryCode} 새 코드, 이 세션 밖의 세션은 모두 끊는다. 403 → 429(IP, 복구와 같은 상한을 따로
 * 센다) → 401</li>
 * <li>DELETE /api/profile → {} 프로필과 기록을 모두 지운다. 403 → 401</li>
 * </ul>
 * C1 전용 /api/profile/list·switch·demo는 만들지 않는다(없는 /api 경로라 404).
 */
@RestController
class GameProfileController {

	private final ProfileService profiles;

	private final GameSessions sessions;

	private final GameGuard guard;

	private final Upkeep upkeep;

	GameProfileController(ProfileService profiles, GameSessions sessions, GameGuard guard, Upkeep upkeep) {
		this.profiles = profiles;
		this.sessions = sessions;
		this.guard = guard;
		this.upkeep = upkeep;
	}

	@PostMapping("/api/profile")
	Me.WithRecoveryCode create(@RequestBody(required = false) JsonNode body, HttpServletRequest request,
			HttpServletResponse response) {
		guard.sameOrigin(request);
		guard.profileCreate(request);
		ProfileService.Created created = profiles.create(body, GameGuard.loadTest(request));
		sessions.issue(created.profileId(), request, response);
		return Me.WithRecoveryCode.of(profiles.me(created.profileId()), created.recoveryCode());
	}

	@GetMapping("/api/profile")
	Me me(HttpServletRequest request, HttpServletResponse response) {
		GameUser user = sessions.require(request, response);
		upkeep.beforeOwnRead(user);
		return profiles.me(user.profileId());
	}

	@GetMapping("/api/profile/nicknames/check")
	Map<String, Object> check(@RequestParam(required = false) String nickname) {
		String clean = Nicknames.clean(nickname);
		return Map.of("nickname", clean, "available", profiles.nicknameAvailable(clean));
	}

	@PostMapping("/api/profile/logout")
	Map<String, Object> logout(HttpServletRequest request, HttpServletResponse response) {
		guard.sameOrigin(request);
		sessions.end(request, response);
		return Map.of();
	}

	@PostMapping("/api/profile/restore")
	Me restore(@RequestBody(required = false) JsonNode body, HttpServletRequest request, HttpServletResponse response) {
		guard.sameOrigin(request);
		guard.restore(request);
		long profileId = profiles.restore(body);
		sessions.issue(profileId, request, response);
		return profiles.me(profileId);
	}

	@PostMapping("/api/profile/recovery-code")
	Map<String, String> newRecoveryCode(HttpServletRequest request, HttpServletResponse response) {
		guard.sameOrigin(request);
		guard.newRecoveryCode(request);
		GameUser user = sessions.require(request, response);
		String code = profiles.rotateRecoveryCode(user.profileId());
		sessions.dropOthers(user);
		return Map.of("recoveryCode", code);
	}

	@DeleteMapping("/api/profile")
	Map<String, Object> delete(HttpServletRequest request, HttpServletResponse response) {
		guard.sameOrigin(request);
		GameUser user = sessions.require(request, response);
		profiles.delete(user.profileId());
		GameCookie.clear(response);
		return Map.of();
	}

}
