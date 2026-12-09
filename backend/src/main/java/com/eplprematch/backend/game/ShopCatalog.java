package com.eplprematch.backend.game;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * 치장(꾸미기 상점) 아이템 목록. frontend/src/api/local/shopItems.js(C1, 12-09 팀원 시안)를 순서·값 그대로 옮겼다. 바꿀 때는 두 곳을
 * 같이 바꾼다. 프론트(lib/cosmetics.js)는 이 값의 id·shape·color로 모양을 고른다.
 * 업적 아이템(price null, achievement 있음)은 아직 지급하지 않고 사지도 못한다(409 item: achievement only). 조건은 팀원 확인 전.
 * 목록에서 뺀 아이템(12-09 e-hex·t-over)은 V19가 산 값을 돌려주고(refund, retire:아이템 id) 보유 행을 지웠고, DB가 다시 못 갖게
 * 막는다. 구단 로고를 쓰지 않은 자체 디자인이다.
 */
final class ShopCatalog {

	/** 분류 (DB CHECK V18과 같다). bg = 프로필 배경 (12-09) */
	static final List<String> CATEGORIES = List.of("frame", "emblem", "title", "name", "bg");

	/** C1 아이템 모양. 없는 값은 null (conventions: 키를 빼지 않는다) */
	record ShopItem(String id, String category, String name, Integer price, String color, String shape, String tag,
			String achievement) {
	}

	static final List<ShopItem> ITEMS = List.of(
			new ShopItem("f-silver", "frame", "실버 링", 1500, "#C3CAD5", null, null, null),
			new ShopItem("f-grass", "frame", "잔디 링", 2000, "#4CBF6E", null, null, null),
			new ShopItem("f-blue", "frame", "블루 링", 3000, "#6E9BF2", null, null, null),
			new ShopItem("f-mint", "frame", "민트 링", 3000, "#5DCAA5", null, null, null),
			new ShopItem("f-gold", "frame", "골드 링", 8000, "#F2C46D", null, null, null),
			new ShopItem("f-season", "frame", "시즌 링", 15000, "#E8772E", null, "시즌 한정", null),
			new ShopItem("f-holo", "frame", "홀로그램 링", 20000, "#B983FF", null, null, null),
			new ShopItem("f-roundwin", "frame", "전승 링", null, "#5DCAA5", null, null, "라운드 전부 적중"),
			new ShopItem("e-shield", "emblem", "방패", 1200, "#6E9BF2", "shield", null, null),
			new ShopItem("e-ball", "emblem", "축구공", 1500, "#E8ECF1", "ball", null, null),
			new ShopItem("e-whistle", "emblem", "호루라기", 2000, "#B9C2CF", "whistle", null, null),
			new ShopItem("e-star", "emblem", "별", 2500, "#F2C46D", "star", null, null),
			new ShopItem("e-bolt", "emblem", "번개", 4000, "#E8772E", "bolt", null, null),
			new ShopItem("e-flame", "emblem", "불꽃", 6000, "#FF8A3D", "flame", null, null),
			new ShopItem("e-crown", "emblem", "왕관", 12000, "#F2C46D", "crown", null, null),
			new ShopItem("e-trophy", "emblem", "트로피", null, "#5DCAA5", "trophy", null, "10경기 연속 적중"),
			new ShopItem("e-first", "emblem", "첫 적중", null, "#5DCAA5", "first", null, "첫 예측 적중"),
			new ShopItem("e-modelwin", "emblem", "모델 상대 승리", null, "#6E9BF2", "modelwin", null, "시즌 수익 모델 초과"),
			new ShopItem("t-analyst", "title", "데이터 분석가", 2000, null, null, null, null),
			new ShopItem("t-upset", "title", "언더독 마스터", 3000, null, null, null, null),
			new ShopItem("t-killer", "title", "전술 마스터", 10000, null, null, null, null),
			new ShopItem("t-star", "title", "시즌의 주인공", 15000, null, null, null, null),
			new ShopItem("t-heart", "title", "강심장", null, null, null, null, "라운드 역배 5개+ 전부 적중"),
			new ShopItem("t-attend", "title", "개근상", null, null, null, null, "30일 출석"),
			new ShopItem("t-multi", "title", "배당 킬러", null, null, null, null, "×50+ 적중"),
			new ShopItem("n-blue", "name", "블루 닉네임", 1000, "#8FB0F5", null, null, null),
			new ShopItem("n-mint", "name", "민트 닉네임", 1000, "#7FD9BC", null, null, null),
			new ShopItem("n-orange", "name", "오렌지 닉네임", 1500, "#F2A46A", null, null, null),
			new ShopItem("n-lavender", "name", "라벤더 닉네임", 1500, "#B9A6F2", null, null, null),
			new ShopItem("n-red", "name", "레드 닉네임", 1500, "#FF7A7A", null, null, null),
			new ShopItem("n-gold", "name", "골드 닉네임", 3000, "#F2C46D", null, null, null),
			new ShopItem("n-rainbow", "name", "무지개 닉네임", 8000, "#B983FF", null, null, null),
			new ShopItem("b-grass", "bg", "잔디", 2500, "#2A7444", null, null, null),
			new ShopItem("b-night", "bg", "경기장 밤", 6000, "#18305E", null, null, null),
			new ShopItem("b-aurora", "bg", "오로라", 8000, "#18213D", null, null, null),
			new ShopItem("b-golden", "bg", "골든 아워", 9000, "#F5768C", null, null, null),
			new ShopItem("b-galaxy", "bg", "은하수", 16000, "#141C38", null, null, null));

	static final Map<String, ShopItem> BY_ID = ITEMS.stream()
		.collect(Collectors.toMap(ShopItem::id, Function.identity(), (a, b) -> a, LinkedHashMap::new));

	private ShopCatalog() {
	}

	/** 거래 내역 문구용 이름 (C1 lib/cosmetics.js itemLabel과 같다): 휘장·배경은 이름만으로 뜻이 안 보여 꼬리를 붙인다(별 → 별 휘장) */
	static String label(ShopItem item) {
		return switch (item.category()) {
			case "emblem" -> item.name() + " 휘장";
			case "bg" -> item.name() + " 배경";
			default -> item.name();
		};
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
