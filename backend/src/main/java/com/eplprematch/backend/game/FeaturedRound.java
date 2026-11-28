package com.eplprematch.backend.game;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

import tools.jackson.databind.JsonNode;

import com.eplprematch.backend.match.MatchSummary;

/**
 * 이번 라운드와 그 라운드의 주요 매치 5경기 (예측 게임에서 예측할 수 있는 경기 후보).
 * <p>
 * 프론트 frontend/src/lib/rounds.js의 currentRound와 frontend/src/lib/featured.js의 pickFeatured를 옮겼다(stage-4 intent
 * 결정 5). 다른 점 둘: <b>표시용 예측이 없는 경기는 고르지 않는다</b>(예측 게임 화면이 예측 없는 경기를 그리지 못한다),
 * <b>이번 라운드는 연기·취소된 경기로 정하지 않는다</b>(리뷰 ③, 프론트 rounds.js는 아직 옛 규칙).
 * <ol>
 * <li>라운드: 경기를 matchday로 묶어, 끝남(FINISHED·AWARDED)·POSTPONED·CANCELLED가 아닌 경기가 있는 첫 라운드(없으면 마지막
 * 라운드)</li>
 * <li>후보: 그 라운드의 끝나지 않았고(FINISHED·AWARDED가 아님) 표시용 예측이 있는 경기</li>
 * <li>features.eloHome·eloAway가 둘 다 있는 후보를 같은 modelVersion끼리만 비교한다(xg-poisson-v1이 있으면 그것, 없으면 가장
 * 많은 모델, 같으면 먼저 나온 모델). Elo 합 큰 순 → 킥오프 → id</li>
 * <li>모자라면 나머지 후보를 킥오프 → id 순으로 채워 5경기</li>
 * </ol>
 */
public final class FeaturedRound {

	public static final int COUNT = 5;

	public static final String PREFERRED_MODEL = "xg-poisson-v1";

	/** 끝난 경기로 보는 상태: FINISHED와 AWARDED(몰수 등으로 결과가 정해진 경기, 리뷰 ⑧. 정산도 점수가 있으면 FINISHED와 같다) */
	static final Set<String> DONE = Set.of("FINISHED", "AWARDED");

	/** 이번 라운드 판정에서 빼는 상태 (연기·취소) */
	static final Set<String> SET_ASIDE = Set.of("POSTPONED", "CANCELLED");

	private static final Comparator<MatchSummary> BY_KICKOFF = Comparator.comparing(MatchSummary::kickoffAt)
		.thenComparing(MatchSummary::id);

	/** matchday는 경기가 없으면 null */
	public record Round(Integer matchday, List<MatchSummary> matches) {
	}

	private FeaturedRound() {
	}

	/** seasonMatches: 현재 시즌 경기 전부 (/api/matches와 같은 요약) */
	public static Round of(List<MatchSummary> seasonMatches) {
		Map<Short, List<MatchSummary>> rounds = new TreeMap<>();
		for (MatchSummary m : seasonMatches) {
			if (m.matchday() != null) {
				rounds.computeIfAbsent(m.matchday(), (k) -> new ArrayList<>()).add(m);
			}
		}
		if (rounds.isEmpty()) {
			return new Round(null, List.of());
		}
		Map.Entry<Short, List<MatchSummary>> current = null;
		for (Map.Entry<Short, List<MatchSummary>> e : rounds.entrySet()) {
			current = e;
			if (e.getValue().stream().anyMatch(FeaturedRound::stillToPlay)) {
				break;
			}
		}
		return new Round(current.getKey().intValue(), pick(current.getValue()));
	}

	static List<MatchSummary> pick(List<MatchSummary> roundMatches) {
		List<MatchSummary> open = roundMatches.stream()
			.filter((m) -> !DONE.contains(m.status()) && m.prediction() != null)
			.sorted(BY_KICKOFF)
			.toList();
		List<MatchSummary> rated = open.stream().filter(FeaturedRound::hasElo).toList();
		Map<String, Integer> counts = new LinkedHashMap<>();
		for (MatchSummary m : rated) {
			counts.merge(m.prediction().modelVersion(), 1, Integer::sum);
		}
		String version = counts.containsKey(PREFERRED_MODEL) ? PREFERRED_MODEL : mostCommon(counts);
		List<MatchSummary> ranked = rated.stream()
			.filter((m) -> m.prediction().modelVersion().equals(version))
			.sorted(Comparator.comparingDouble(FeaturedRound::eloSum).reversed().thenComparing(BY_KICKOFF))
			.toList();
		List<MatchSummary> out = new ArrayList<>(ranked);
		open.stream().filter((m) -> !ranked.contains(m)).forEach(out::add);
		return List.copyOf(out.subList(0, Math.min(COUNT, out.size())));
	}

	/**
	 * 이번 라운드를 정하는 경기: 끝나지 않았고 연기·취소도 아님. 연기·취소된 경기는 원래 라운드 번호를 그대로 가져서, 이것까지 세면
	 * 그 라운드가 몇 주(취소면 시즌 끝까지) '이번 라운드'로 남아 다른 경기를 예측할 수 없다(리뷰 ③)
	 */
	static boolean stillToPlay(MatchSummary m) {
		return !DONE.contains(m.status()) && !SET_ASIDE.contains(m.status());
	}

	private static String mostCommon(Map<String, Integer> counts) {
		String best = null;
		int max = 0;
		for (Map.Entry<String, Integer> e : counts.entrySet()) {
			if (e.getValue() > max) {
				best = e.getKey();
				max = e.getValue();
			}
		}
		return best;
	}

	/** features.eloHome·eloAway가 둘 다 0이 아닌 숫자 (프론트의 '값이 있음'과 같다) */
	static boolean hasElo(MatchSummary m) {
		JsonNode f = m.prediction().features();
		return f != null && nonZero(f.get("eloHome")) && nonZero(f.get("eloAway"));
	}

	private static boolean nonZero(JsonNode n) {
		return n != null && n.isNumber() && n.doubleValue() != 0 && !Double.isNaN(n.doubleValue());
	}

	static double eloSum(MatchSummary m) {
		JsonNode f = m.prediction().features();
		return f.get("eloHome").doubleValue() + f.get("eloAway").doubleValue();
	}

}
