package com.eplprematch.backend.game;

import java.util.Optional;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * GET /api/game/leaderboard → {scope:'server', participants, top[{rank, name, profit}], model{name, profit, stake, rank},
 * me{name, profit, rank|null}|null, aboveModel, meAboveModel}. 프로필 없이도 볼 수 있다(me null). 모델 기준선은 서버별 짧은
 * 캐시(GameReadCache), 참여자 줄은 늘 DB에서.
 */
@RestController
class GameLeaderboardController {

	private final GameSessions sessions;

	private final Upkeep upkeep;

	private final LeaderboardService boards;

	private final GameReadCache cache;

	GameLeaderboardController(GameSessions sessions, Upkeep upkeep, LeaderboardService boards, GameReadCache cache) {
		this.sessions = sessions;
		this.upkeep = upkeep;
		this.boards = boards;
		this.cache = cache;
	}

	@GetMapping("/api/game/leaderboard")
	LeaderboardService.Board leaderboard(HttpServletRequest request, HttpServletResponse response) {
		Optional<GameUser> user = sessions.current(request, response);
		upkeep.beforeBoardRead();
		return boards.board(user.map(GameUser::profileId).orElse(null), cache.season().modelProfit());
	}

}
