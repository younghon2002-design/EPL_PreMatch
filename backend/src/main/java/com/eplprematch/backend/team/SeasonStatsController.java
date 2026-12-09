package com.eplprematch.backend.team;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.team.SeasonStatsViews.SeasonStats;

@RestController
class SeasonStatsController {

	private final SeasonStatsService service;

	private final AppProperties app;

	SeasonStatsController(SeasonStatsService service, AppProperties app) {
		this.service = service;
		this.app = app;
	}

	/** 현재 시즌(app.season) 팀 시즌 기록. 없는 팀은 404 (팀 상세와 같은 문구) */
	@GetMapping("/api/teams/{id}/season-stats")
	SeasonStats seasonStats(@PathVariable int id) {
		return service.forTeam(id, (short) app.season())
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Team " + id + " not found"));
	}

}
