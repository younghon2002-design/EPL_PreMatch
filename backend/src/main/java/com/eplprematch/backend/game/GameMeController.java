package com.eplprematch.backend.game;

import java.util.Map;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import tools.jackson.databind.JsonNode;

/**
 * 내 지갑·출석·알림 설정 (C2, C1과 같은 주소·모양). 모두 프로필이 필요하다(없으면 401 profile required).
 * <ul>
 * <li>GET /api/me/wallet → {balance, inPlay, potential, profit, checkedInToday, history[최근 50, 최신순]{at, type, text, delta,
 * balance}}</li>
 * <li>POST /api/me/check-in → {balance} / 409 check-in: already today. 403 → 401 → 409</li>
 * <li>GET·PUT /api/me/alerts → {teamIds, lineup, bigChange, result, gameDeadline} (저장만, 발송 없음). PUT은 403 → 401 → 400</li>
 * </ul>
 */
@RestController
class GameMeController {

	private final GameSessions sessions;

	private final GameGuard guard;

	private final Upkeep upkeep;

	private final WalletService wallets;

	private final AlertSettings alerts;

	GameMeController(GameSessions sessions, GameGuard guard, Upkeep upkeep, WalletService wallets, AlertSettings alerts) {
		this.sessions = sessions;
		this.guard = guard;
		this.upkeep = upkeep;
		this.wallets = wallets;
		this.alerts = alerts;
	}

	@GetMapping("/api/me/wallet")
	WalletService.Wallet wallet(HttpServletRequest request, HttpServletResponse response) {
		GameUser user = sessions.require(request, response);
		upkeep.beforeOwnRead(user);
		return wallets.view(user.profileId());
	}

	@PostMapping("/api/me/check-in")
	Map<String, Integer> checkIn(HttpServletRequest request, HttpServletResponse response) {
		guard.sameOrigin(request);
		GameUser user = sessions.require(request, response);
		return Map.of("balance", wallets.checkIn(user.profileId()));
	}

	@GetMapping("/api/me/alerts")
	AlertSettings.Alerts getAlerts(HttpServletRequest request, HttpServletResponse response) {
		return alerts.get(sessions.require(request, response).profileId());
	}

	@PutMapping("/api/me/alerts")
	AlertSettings.Alerts putAlerts(@RequestBody(required = false) JsonNode body, HttpServletRequest request,
			HttpServletResponse response) {
		guard.sameOrigin(request);
		GameUser user = sessions.require(request, response);
		return alerts.put(user.profileId(), body);
	}

}
