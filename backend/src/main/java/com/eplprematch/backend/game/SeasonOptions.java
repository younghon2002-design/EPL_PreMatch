package com.eplprematch.backend.game;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;

import org.springframework.stereotype.Component;

import tools.jackson.databind.JsonNode;

import com.eplprematch.backend.match.RewardMultiplier;
import com.eplprematch.backend.prediction.ModelResultRepository;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 시즌 특별 예측(우승팀) 선택지 (C1 seasonOptions와 같다): 가장 늦게 적재된 시즌 시뮬레이션(/api/simulation과 같은 결과)의 우승 확률
 * 상위 4팀 + '그 외 팀'(teamId 0, 확률 = 1 − 네 팀 합, 최소 0.001). 배수는 1 ÷ (확률 × 1.05). 시뮬레이션이 없으면 빈 목록.
 * 확률이 0 이하인 팀은 고르지 않는다(배수가 없다).
 */
@Component
class SeasonOptions {

	static final int TOP = 4;

	static final int OTHERS = 0;

	static final String OTHERS_LABEL = "그 외 팀";

	private static final BigDecimal MIN_OTHERS = new BigDecimal("0.001");

	record Option(int teamId, TeamSummary team, BigDecimal p, BigDecimal multiplier, String label) {

		String name() {
			return (team != null) ? team.nameKo() : label;
		}

	}

	private final ModelResultRepository results;

	private final TeamDirectory teams;

	SeasonOptions(ModelResultRepository results, TeamDirectory teams) {
		this.results = results;
		this.teams = teams;
	}

	List<Option> current() {
		JsonNode payload = results.findFirstByKindOrderByGeneratedAtDescModelVersionAsc("simulation")
			.map((r) -> r.getPayload())
			.orElse(null);
		JsonNode items = (payload == null) ? null : payload.get("items");
		if (items == null || !items.isArray() || items.isEmpty()) {
			return List.of();
		}
		Map<Integer, TeamSummary> byId = teams.byId();
		record Candidate(TeamSummary team, BigDecimal p) {
		}
		List<Candidate> candidates = new ArrayList<>();
		for (JsonNode item : items) {
			JsonNode team = item.get("team");
			JsonNode title = item.get("title");
			if (team == null || team.get("id") == null || !team.get("id").canConvertToInt() || title == null
					|| !title.isNumber()) {
				continue;
			}
			TeamSummary summary = byId.get(team.get("id").intValue());
			BigDecimal p = title.decimalValue();
			if (summary != null && p.signum() > 0) {
				candidates.add(new Candidate(summary, p));
			}
		}
		List<Candidate> top = candidates.stream()
			.sorted(Comparator.comparing(Candidate::p).reversed())
			.limit(TOP)
			.toList();
		List<Option> out = new ArrayList<>();
		BigDecimal sum = BigDecimal.ZERO;
		for (Candidate c : top) {
			out.add(new Option(c.team().id(), c.team(), c.p(), RewardMultiplier.of(c.p()), null));
			sum = sum.add(c.p());
		}
		BigDecimal rest = BigDecimal.ONE.subtract(sum).max(MIN_OTHERS);
		out.add(new Option(OTHERS, null, rest, RewardMultiplier.of(rest), OTHERS_LABEL));
		return out;
	}

}
