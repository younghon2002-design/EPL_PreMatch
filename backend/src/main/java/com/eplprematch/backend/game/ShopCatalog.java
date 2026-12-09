package com.eplprematch.backend.game;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * 꾸미기 상점 아이템 목록. frontend/src/api/local/shopItems.js(C1)를 그대로 옮겼다. 바꿀 때는 두 곳을 같이 바꾼다.
 * 업적 아이템(price null, achievement 있음)은 이번 범위에서 지급하지 않고 사지도 못한다(409 item: achievement only).
 * 구단 로고를 쓰지 않은 자체 디자인이다.
 */
final class ShopCatalog {

	/** 분류 (DB CHECK V18과 같다). bg = 프로필 배경 (12-09) */
	static final List<String> CATEGORIES = List.of("frame", "emblem", "title", "name", "bg");

	/** C1 아이템 모양. 없는 값은 null (conventions: 키를 빼지 않는다) */
	record ShopItem(String id, String category, String name, Integer price, String color, String shape, String tag,
			String achievement) {
	}

	static final List<ShopItem> ITEMS = List.of(
			new ShopItem("f-silver", "frame", "실버 링", 300, "#C3CAD5", null, null, null),
			new ShopItem("f-blue", "frame", "블루 링", 500, "#6E9BF2", null, null, null),
			new ShopItem("f-mint", "frame", "민트 링", 500, "#5DCAA5", null, null, null),
			new ShopItem("f-gold", "frame", "골드 링", 800, "#F2C46D", null, null, null),
			new ShopItem("f-season", "frame", "26/27 시즌 링", 1200, "#E8772E", null, "시즌 한정", null),
			new ShopItem("e-hex", "emblem", "육각 휘장", 200, "#C3CAD5", "hex", null, null),
			new ShopItem("e-shield", "emblem", "방패 휘장", 300, "#6E9BF2", "shield", null, null),
			new ShopItem("e-star", "emblem", "별 휘장", 400, "#F2C46D", "star", null, null),
			new ShopItem("e-bolt", "emblem", "번개 휘장", 600, "#E8772E", "bolt", null, null),
			new ShopItem("e-crown", "emblem", "왕관 휘장", 1500, "#F2C46D", "crown", null, null),
			new ShopItem("e-trophy", "emblem", "트로피 휘장", null, "#5DCAA5", "trophy", null, "10경기 연속 적중"),
			new ShopItem("t-upset", "title", "이변 사냥꾼", 500, null, null, null, null),
			new ShopItem("t-over", "title", "오버 2.5 장인", 400, null, null, null, null),
			new ShopItem("t-killer", "title", "모델 킬러", 1000, null, null, null, null),
			new ShopItem("t-attend", "title", "개근상", null, null, null, null, "30일 출석"),
			new ShopItem("n-blue", "name", "블루 닉네임", 250, "#8FB0F5", null, null, null),
			new ShopItem("n-mint", "name", "민트 닉네임", 250, "#7FD9BC", null, null, null),
			new ShopItem("n-orange", "name", "오렌지 닉네임", 250, "#F2A46A", null, null, null),
			new ShopItem("n-lavender", "name", "라벤더 닉네임", 250, "#B9A6F2", null, null, null));

	static final Map<String, ShopItem> BY_ID = ITEMS.stream()
		.collect(Collectors.toMap(ShopItem::id, Function.identity(), (a, b) -> a, LinkedHashMap::new));

	private ShopCatalog() {
	}

	/** 분류 → 장착한 아이템(없으면 null). 모든 분류 키를 늘 둔다 */
	static Map<String, ShopItem> equippedItems(Map<String, String> categoryToItemId) {
		Map<String, ShopItem> out = new LinkedHashMap<>();
		for (String c : CATEGORIES) {
			String id = categoryToItemId.get(c);
			out.put(c, (id == null) ? null : BY_ID.get(id));
		}
		return out;
	}

	/** 분류 → 장착한 아이템 id(없으면 null). 구매·장착 응답(C1: id) */
	static Map<String, String> equippedIds(Map<String, String> categoryToItemId) {
		Map<String, String> out = new LinkedHashMap<>();
		for (String c : CATEGORIES) {
			out.put(c, categoryToItemId.get(c));
		}
		return out;
	}

}
