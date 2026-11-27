package com.eplprematch.backend.game;

import java.util.Optional;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.eplprematch.backend.match.MatchService;

/**
 * GET /api/game/leaderboard → {scope:'server', participants, top[{rank, name, profit}], model{name, profit, stake, rank},
 * me{name, profit, rank|null}|null, aboveModel, meAboveModel}. 프로필 없이도 볼 수 있다(me null).
 */
@RestController
class GameLeaderboardController {

	private final GameSessions sessions;

	private final Upkeep upkeep;

	private final LeaderboardService boards;

	private final MatchService matches;

	GameLeaderboardController(GameSessions sessions, Upkeep upkeep, LeaderboardService boards, MatchService matches) {
		this.sessions = sessions;
		this.upkeep = upkeep;
		this.boards = boards;
		this.matches = matches;
	}

	@GetMapping("/api/game/leaderboard")
	LeaderboardService.Board leaderboard(HttpServletRequest request, HttpServletResponse response) {
		Optional<GameUser> user = sessions.current(request, response);
		upkeep.beforeBoardRead();
		return boards.board(user.map(GameUser::profileId).orElse(null), matches.search(null, null, null, null));
	}

}
