package com.eplprematch.backend.standing;

import java.util.Map;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.eplprematch.backend.common.ItemsResponse;
import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

@RestController
class StandingController {

	private final StandingRepository standings;

	private final TeamDirectory teams;

	private final AppProperties app;

	StandingController(StandingRepository standings, TeamDirectory teams, AppProperties app) {
		this.standings = standings;
		this.teams = teams;
		this.app = app;
	}

	@GetMapping("/api/standings")
	ItemsResponse<StandingRow> list() {
		Map<Integer, TeamSummary> teamById = teams.byId();
		return new ItemsResponse<>(standings.findBySeasonOrderByPositionAsc((short) app.season())
			.stream()
			.map((s) -> StandingRow.from(s, teamById.get(s.getTeamId())))
			.toList());
	}

}
