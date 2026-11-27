package com.eplprematch.backend.game;

import java.time.Clock;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.JsonNode;

/**
 * 꾸미기 상점 (C1 /api/shop·구매·장착과 같은 규칙). 포인트로만 사고 환불·선물·현금화는 없다. 사면 바로 장착한다.
 * 업적 아이템은 이번 범위에서 지급하지 않고 사지도 못한다.
 */
@Service
class ShopService {

	private final JdbcTemplate jdbc;

	private final GameTx tx;

	private final Clock clock;

	private final Upkeep upkeep;

	private final ProfileService profiles;

	ShopService(JdbcTemplate jdbc, GameTx tx, Clock gameClock, Upkeep upkeep, ProfileService profiles) {
		this.jdbc = jdbc;
		this.tx = tx;
		this.clock = gameClock;
		this.upkeep = upkeep;
		this.profiles = profiles;
	}

	/** 목록의 아이템 한 줄 = 카탈로그 + 내가 가졌는지·장착했는지 */
	record Entry(String id, String category, String name, Integer price, String color, String shape, String tag,
			String achievement, boolean owned, boolean equipped) {
	}

	record Shop(Integer balance, List<Entry> items) {
	}

	record Purchase(int balance, List<String> owned, Map<String, String> equipped) {
	}

	record Equipped(Map<String, String> equipped) {
	}

	Shop shop(Long profileId) {
		Set<String> owned = (profileId == null) ? Set.of() : owned(profileId);
		Map<String, String> equipped = (profileId == null) ? Map.of() : profiles.equipped(profileId);
		List<Entry> items = new ArrayList<>();
		for (ShopCatalog.ShopItem i : ShopCatalog.ITEMS) {
			items.add(new Entry(i.id(), i.category(), i.name(), i.price(), i.color(), i.shape(), i.tag(), i.achievement(),
					owned.contains(i.id()), i.id().equals(equipped.get(i.category()))));
		}
		Integer balance = (profileId == null) ? null
				: jdbc.queryForObject("SELECT balance FROM game_profiles WHERE profile_id = ?", Integer.class, profileId);
		return new Shop(balance, items);
	}

	/** 검사 순서(C1): 404 → (내 정산) → 409 업적 전용 → 409 이미 보유 → 409 포인트 부족 */
	Purchase purchase(long profileId, String itemId) {
		ShopCatalog.ShopItem item = ShopCatalog.BY_ID.get(itemId);
		if (item == null) {
			throw new ResponseStatusException(HttpStatus.NOT_FOUND, "item not found");
		}
		Instant now = clock.instant();
		return tx.run(() -> {
			Account account = Account.lock(jdbc, profileId, now);
			upkeep.locked(account);
			if (item.achievement() != null || item.price() == null) {
				throw conflict("item: achievement only");
			}
			if (owned(profileId).contains(item.id())) {
				throw conflict("item: already owned");
			}
			if (account.balance < item.price()) {
				throw conflict(Account.INSUFFICIENT);
			}
			account.add("shop", "꾸미기 상점 · " + item.name() + " 구매", -item.price(), null);
			jdbc.update("UPDATE game_owned_items SET equipped = false WHERE profile_id = ? AND category = ? AND equipped",
					profileId, item.category());
			jdbc.update("""
					INSERT INTO game_owned_items (profile_id, item_id, category, equipped, acquired_at) VALUES (?, ?, ?, true, ?)
					""", profileId, item.id(), item.category(), Account.at(now));
			account.save();
			return new Purchase(account.balance, ownedInOrder(profileId), ShopCatalog.equippedIds(profiles.equipped(profileId)));
		});
	}

	/** {category, itemId|null}: itemId가 없으면 그 분류를 벗는다. 400 category: invalid → 409 item: not owned */
	Equipped equip(long profileId, JsonNode body) {
		String category = ProfileService.text(body, "category");
		if (!ShopCatalog.CATEGORIES.contains(category)) {
			throw ProfileService.bad("category: invalid");
		}
		String itemId = ProfileService.text(body, "itemId");
		Instant now = clock.instant();
		return tx.run(() -> {
			Account account = Account.lock(jdbc, profileId, now);
			upkeep.locked(account);
			if (!itemId.isEmpty()) {
				ShopCatalog.ShopItem item = ShopCatalog.BY_ID.get(itemId);
				if (item == null || !item.category().equals(category) || !owned(profileId).contains(itemId)) {
					throw conflict("item: not owned");
				}
			}
			jdbc.update("UPDATE game_owned_items SET equipped = false WHERE profile_id = ? AND category = ? AND equipped",
					profileId, category);
			if (!itemId.isEmpty()) {
				jdbc.update("UPDATE game_owned_items SET equipped = true WHERE profile_id = ? AND item_id = ?", profileId,
						itemId);
			}
			account.save();
			return new Equipped(ShopCatalog.equippedIds(profiles.equipped(profileId)));
		});
	}

	private Set<String> owned(long profileId) {
		return new HashSet<>(ownedInOrder(profileId));
	}

	private List<String> ownedInOrder(long profileId) {
		return jdbc.queryForList(
				"SELECT item_id FROM game_owned_items WHERE profile_id = ? ORDER BY acquired_at, item_id", String.class,
				profileId);
	}

	private static ResponseStatusException conflict(String detail) {
		return new ResponseStatusException(HttpStatus.CONFLICT, detail);
	}

}
