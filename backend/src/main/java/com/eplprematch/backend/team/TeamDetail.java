package com.eplprematch.backend.team;

import java.util.List;

import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.player.UnavailablePlayer;

/**
 * 팀 상세. startingXI 규칙은 StartingXiCalculator.
 */
public record TeamDetail(TeamSummary team, StartingXi startingXI, Squad squad, List<UnavailablePlayer> unavailable,
		List<MatchSummary> upcomingMatches) {

	/** 포지션별 스쿼드(status u·n 제외). 각 목록은 출전 시간 많은 순, 같으면 이름순 */
	public record Squad(List<SquadPlayer> gkp, List<SquadPlayer> def, List<SquadPlayer> mid, List<SquadPlayer> fwd) {

	}

	public record SquadPlayer(Integer id, String webName, String position, String status, Short chanceOfPlayingNext,
			Short starts, Integer minutes) {

	}

}
