package com.eplprematch.backend.lineup;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 선수의 '평소 자리'(12-09 베스트 11). 순수 함수라 DB를 모른다(lineups.players jsonb 텍스트는 {@link #slots}로 슬롯으로 바꾼다).
 * 예상 선발 자리 물려받기(lambdas/load_to_rds/lineup_grid.py의 resolve·normalize·usual_positions)와 같은 정의다:
 * <ul>
 * <li>한 경기 자리: 실제 라인업(lineups kind actual) 슬롯의 grid "행:열"을 그 경기 안에서 정규화한다. y = (행 - 1) / (마지막 행 -
 * 1)(골키퍼 0, 가장 앞 1, 행이 하나뿐이면 0), x = (열 - 0.5) / 그 행 인원(그 팀의 왼쪽 0). 마지막 행·행 인원은 그 경기의 올바른 grid
 * 전부(누구인지 모르는 자리 포함)로 센다</li>
 * <li>슬롯 → 선수: 슬롯 player_id, 없으면 슬롯 apifootball_id = players.apifootball_id인 선수. 한 경기에서 두 슬롯이 같은 선수로
 * 풀리면 그 경기는 쓰지 않는다(추측하지 않는다). 그 선수 슬롯의 grid가 "행:열"이 아니어도 쓰지 않는다</li>
 * <li>평소 자리: 자리를 찾은 경기들의 x·y 단순 평균. {@link #MIN_STARTS}경기 미만이면 없음(API null)</li>
 * </ul>
 * 넓이(|x - 0.5|)는 lineup_grid가 짝을 지을 때만 쓰므로 여기서는 쓰지 않는다. 좌우를 오가는 선수의 x는 가운데 쪽으로 평균된다.
 * 같은 결과인지는 lineup_grid로 만든 golden(test resources bestxi/usual-position-golden.json)으로 확인한다.
 */
public final class UsualPosition {

	/** 평소 자리를 내려면 자리를 찾은 선발 경기가 이만큼 있어야 한다 */
	public static final int MIN_STARTS = 3;

	/** API 값의 소수 자리 (HALF_UP) */
	public static final int SCALE = 3;

	private static final Pattern GRID = Pattern.compile("(\\d+):(\\d+)");

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private UsualPosition() {
	}

	/** 실제 라인업 슬롯 하나 (lineups.players 원소의 player_id·apifootball_id·grid) */
	public record Slot(Integer playerId, Integer apifootballId, String grid) {

	}

	/** 정규화한 자리. x = 좌우(왼쪽 0), y = 앞뒤(골키퍼 0) */
	public record Spot(double x, double y) {

	}

	/** 평균 자리와 자리를 찾은 경기 수 */
	public record Usual(int starts, double x, double y) {

		/** API 값: MIN_STARTS 미만이면 empty, 아니면 소수 셋째 자리로 반올림 */
		public Optional<Spot> forApi() {
			return (starts < MIN_STARTS) ? Optional.empty() : Optional.of(new Spot(round(x), round(y)));
		}

	}

	/** "행:열" → {행, 열}. 아니면 null */
	static int[] parse(String grid) {
		if (grid == null) {
			return null;
		}
		Matcher m = GRID.matcher(grid);
		return m.matches() ? new int[] { Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)) } : null;
	}

	/** 한 경기 라인업에서 그 선수의 자리. 못 찾거나, 두 슬롯이 그 선수로 풀리거나, 그 슬롯 grid가 잘못되면 empty */
	static Optional<Spot> spot(List<Slot> slots, int playerId, Integer apifootballId) {
		List<Slot> mine = slots.stream().filter((s) -> owns(s, playerId, apifootballId)).toList();
		if (mine.size() != 1) {
			return Optional.empty();
		}
		int[] at = parse(mine.get(0).grid());
		if (at == null) {
			return Optional.empty();
		}
		List<int[]> layout = slots.stream().map((s) -> parse(s.grid())).filter(Objects::nonNull).toList();
		int last = layout.stream().mapToInt((g) -> g[0]).max().orElse(at[0]);
		long width = layout.stream().filter((g) -> g[0] == at[0]).count();
		double y = (last > 1) ? (at[0] - 1) / (double) (last - 1) : 0.0;
		double x = (at[1] - 0.5) / Math.max(width, 1);
		return Optional.of(new Spot(x, y));
	}

	/** 라인업들(경기마다 한 팀)의 평균 자리. 자리를 찾은 경기가 없으면 empty */
	public static Optional<Usual> usual(List<List<Slot>> lineups, int playerId, Integer apifootballId) {
		List<Spot> spots = new ArrayList<>();
		for (List<Slot> slots : lineups) {
			spot(slots, playerId, apifootballId).ifPresent(spots::add);
		}
		if (spots.isEmpty()) {
			return Optional.empty();
		}
		double x = 0;
		double y = 0;
		for (Spot s : spots) {
			x += s.x();
			y += s.y();
		}
		return Optional.of(new Usual(spots.size(), x / spots.size(), y / spots.size()));
	}

	/** lineups.players(jsonb 텍스트) → 슬롯 목록. 배열이 아니면 빈 목록, player_id·apifootball_id가 정수가 아니거나 grid가 문자열이 아니면 null */
	public static List<Slot> slots(String players) {
		JsonNode array = JSON.readTree(players);
		if (!array.isArray()) {
			return Collections.emptyList();
		}
		List<Slot> out = new ArrayList<>();
		for (JsonNode s : array) {
			JsonNode grid = s.get("grid");
			out.add(new Slot(intOrNull(s.get("player_id")), intOrNull(s.get("apifootball_id")),
					(grid != null && grid.isString()) ? grid.asString() : null));
		}
		return out;
	}

	/** 슬롯 player_id가 있으면 그 값, 없으면 슬롯 apifootball_id가 그 선수 apifootball_id와 같을 때 그 선수 */
	private static boolean owns(Slot slot, int playerId, Integer apifootballId) {
		if (slot.playerId() != null) {
			return slot.playerId() == playerId;
		}
		return apifootballId != null && apifootballId.equals(slot.apifootballId());
	}

	private static Integer intOrNull(JsonNode node) {
		return (node != null && node.isIntegralNumber()) ? node.asInt() : null;
	}

	private static double round(double value) {
		return BigDecimal.valueOf(value).setScale(SCALE, RoundingMode.HALF_UP).doubleValue();
	}

}
