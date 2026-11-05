package com.eplprematch.backend.player;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.common.ItemsResponse;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

@RestController
class PlayerController {

	static final int MAX_LIMIT = 50;

	private final PlayerRepository players;

	private final TeamDirectory teams;

	PlayerController(PlayerRepository players, TeamDirectory teams) {
		this.players = players;
		this.teams = teams;
	}

	@GetMapping("/api/players")
	ItemsResponse<PlayerRanking> ranking(@RequestParam(defaultValue = "goals") String sort,
			@RequestParam(defaultValue = "20") int limit) {
		if (limit < 1 || limit > MAX_LIMIT) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "limit must be between 1 and " + MAX_LIMIT);
		}
		Pageable top = PageRequest.of(0, limit);
		List<Player> rows = switch (sort) {
			case "goals" -> players.topByGoals(top);
			case "assists" -> players.topByAssists(top);
			case "points" -> players.topByPoints(top);
			default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
					"sort must be one of goals, assists, points");
		};
		Map<Integer, TeamSummary> teamById = teams.byId();
		List<PlayerRanking> items = new ArrayList<>();
		for (Player p : rows) {
			int goals = p.getGoals();
			int assists = p.getAssists();
			items.add(new PlayerRanking(items.size() + 1, p.getPlayerId(), p.getWebName(), p.getPosition(),
					teamById.get(p.getTeamId()), goals, assists, goals + assists, p.getMinutes()));
		}
		return new ItemsResponse<>(items);
	}

}
