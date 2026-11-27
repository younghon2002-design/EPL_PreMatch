package com.eplprematch.backend.game;

import java.util.Optional;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import tools.jackson.databind.JsonNode;

/**
 * 꾸미기 상점 (C2, C1과 같은 주소·모양).
 * <ul>
 * <li>GET /api/shop → {balance|null, items[{id, category, name, price, color, shape, tag, achievement, owned, equipped}]}.
 * 프로필 없이도 볼 수 있다(balance null)</li>
 * <li>POST /api/shop/{itemId}/purchase → {balance, owned[id], equipped{분류: id}}. 403 → 401 → 404 → 409</li>
 * <li>PUT /api/me/equipped {category, itemId|null} → {equipped{분류: id}}. 403 → 401 → 400 → 409</li>
 * </ul>
 */
@RestController
class GameShopController {

	private final GameSessions sessions;

	private final GameGuard guard;

	private final Upkeep upkeep;

	private final ShopService shop;

	GameShopController(GameSessions sessions, GameGuard guard, Upkeep upkeep, ShopService shop) {
		this.sessions = sessions;
		this.guard = guard;
		this.upkeep = upkeep;
		this.shop = shop;
	}

	@GetMapping("/api/shop")
	ShopService.Shop list(HttpServletRequest request, HttpServletResponse response) {
		Optional<GameUser> user = sessions.current(request, response);
		user.ifPresent(upkeep::beforeOwnRead);
		return shop.shop(user.map(GameUser::profileId).orElse(null));
	}

	@PostMapping("/api/shop/{itemId}/purchase")
	ShopService.Purchase purchase(@PathVariable String itemId, HttpServletRequest request, HttpServletResponse response) {
		guard.sameOrigin(request);
		GameUser user = sessions.require(request, response);
		return shop.purchase(user.profileId(), itemId);
	}

	@PutMapping("/api/me/equipped")
	ShopService.Equipped equip(@RequestBody(required = false) JsonNode body, HttpServletRequest request,
			HttpServletResponse response) {
		guard.sameOrigin(request);
		GameUser user = sessions.require(request, response);
		return shop.equip(user.profileId(), body);
	}

}
