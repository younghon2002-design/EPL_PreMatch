package com.eplprematch.backend.team;

import java.time.Instant;
import java.util.List;

import com.eplprematch.backend.match.MatchSummary;

/**
 * 팀 상세. 시즌 주요 선발 피치 배치는 선정 규칙을 정한 뒤 2-2b에서 추가한다.
 */
public record TeamDetail(TeamSummary team, Squad squad, List<UnavailablePlayer> unavailable,
		List<MatchSummary> upcomingMatches) {

	/** 포지션별 스쿼드. 각 목록은 출전 시간 많은 순, 같으면 이름순 */
	public record Squad(List<SquadPlayer> gkp, List<SquadPlayer> def, List<SquadPlayer> mid, List<SquadPlayer> fwd) {

	}

	public record SquadPlayer(Integer id, String webName, String position, String status, Short chanceOfPlayingNext,
			Short starts, Integer minutes) {

	}

	/** status가 a(출전 가능)가 아닌 선수 */
	public record UnavailablePlayer(Integer id, String webName, String position, String status, String news,
			Instant newsAddedAt, Short chanceOfPlayingNext) {

	}

}
