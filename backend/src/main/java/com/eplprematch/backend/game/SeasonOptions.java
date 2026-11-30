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
 * 시즌 특별 예측(우승팀) 선택지: 가장 늦게 적재된 시즌 시뮬레이션(/api/simulation과 같은 결과)의 우승 확률 상위 7팀(11-30 새 게임
 * 화면. 전에는 상위 4팀 + '그 외 팀' teamId 0이었고, 남아 있던 그 외 팀 예측은 V13이 돌려줬다).
 * <ul>
 * <li>배수 = 1 ÷ (확률 × 1.05), 최대 ×50(확률이 아주 낮은 팀이 수백 배가 되지 않게). 저장할 때 예측에 고정되므로 이미 저장된 배수는
 * 그대로다. 경기 예측 배수에는 상한이 없다</li>
 * <li>확률이 0 이하인 팀은 고르지 않는다(배수가 없다). 시뮬레이션이 없거나 쓸 팀이 없으면 빈 목록, 7팀이 안 되면 있는 만큼.
 * 같은 확률은 시뮬레이션 items 순서</li>
 * </ul>
 */
@Component
class SeasonOptions {

	static final int TOP = 7;

	static final BigDecimal MAX_MULTIPLIER = new BigDecimal("50.00");

	/** label은 응답 모양을 지키려고 남긴 자리(옛 '그 외 팀' 이름)라 늘 null */
	record Option(int teamId, TeamSummary team, BigDecimal p, BigDecimal multiplier, String label) {

		String name() {
			return team.nameKo();
		}

	}

	/** 시즌 예측 배수: 경기와 같은 식에 상한 ×50 */
	static BigDecimal multiplier(BigDecimal p) {
		return RewardMultiplier.of(p).min(MAX_MULTIPLIER);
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
		return candidates.stream()
			.sorted(Comparator.comparing(Candidate::p).reversed())
			.limit(TOP)
			.map((c) -> new Option(c.team().id(), c.team(), c.p(), multiplier(c.p()), null))
			.toList();
	}

}
