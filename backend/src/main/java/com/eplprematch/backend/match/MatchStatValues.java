package com.eplprematch.backend.match;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.Map;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 경기 후 한 팀 통계 원본(match_stats.home_stats·away_stats, API-Football statistics의 [{type, value}] 배열)에서 팀 시즌 기록에
 * 쓰는 값만 꺼낸다. 값이 없으면 null이다.
 * <ul>
 * <li>type 이름으로 찾는다. 같은 type이 두 번 나오면 마지막 값을 쓴다(검증 SQL의 jsonb_object_agg와 같다)</li>
 * <li>숫자는 그대로, 문자열은 끝의 %를 떼고 숫자로 바꾼다("64%" → 64, "1.88" → 1.88). 바꿀 수 없는 문자열은 null</li>
 * <li>Yellow Cards·Red Cards는 항목이 있고 값이 null이면 0이다(로컬 원본 100경기: null 114건 모두 경기 이벤트상 0장). 항목이 없으면
 * null</li>
 * <li>원본 형식이 두 가지다(Passes %·goals_prevented가 있는 것, Free Kicks가 있는 것). 여기서 쓰는 type은 두 형식에 다 있다</li>
 * </ul>
 */
public record MatchStatValues(BigDecimal shots, BigDecimal shotsOnTarget, BigDecimal possession, BigDecimal totalPasses,
		BigDecimal accuratePasses, BigDecimal corners, BigDecimal fouls, BigDecimal yellowCards, BigDecimal redCards,
		BigDecimal xg) {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	/** jsonb 원문. null이면 null(통계 행이 없음) */
	public static MatchStatValues parse(String json) {
		return (json != null) ? from(JSON.readTree(json)) : null;
	}

	public static MatchStatValues from(JsonNode array) {
		Map<String, JsonNode> byType = new HashMap<>();
		if (array != null && array.isArray()) {
			for (JsonNode item : array) {
				JsonNode type = item.get("type");
				if (type != null && type.isString()) {
					byType.put(type.asString(), item.get("value"));
				}
			}
		}
		return new MatchStatValues(number(byType, "Total Shots"), number(byType, "Shots on Goal"),
				number(byType, "Ball Possession"), number(byType, "Total passes"), number(byType, "Passes accurate"),
				number(byType, "Corner Kicks"), number(byType, "Fouls"), card(byType, "Yellow Cards"),
				card(byType, "Red Cards"), number(byType, "expected_goals"));
	}

	private static BigDecimal number(Map<String, JsonNode> byType, String type) {
		return number(byType.get(type));
	}

	private static BigDecimal card(Map<String, JsonNode> byType, String type) {
		if (!byType.containsKey(type)) {
			return null;
		}
		JsonNode value = byType.get(type);
		return (value == null || value.isNull()) ? BigDecimal.ZERO : number(value);
	}

	static BigDecimal number(JsonNode value) {
		if (value == null || value.isNull()) {
			return null;
		}
		if (value.isNumber()) {
			return value.decimalValue();
		}
		if (!value.isString()) {
			return null;
		}
		String text = value.asString().strip();
		if (text.endsWith("%")) {
			text = text.substring(0, text.length() - 1).strip();
		}
		try {
			return text.isEmpty() ? null : new BigDecimal(text);
		}
		catch (NumberFormatException ex) {
			return null;
		}
	}

}
