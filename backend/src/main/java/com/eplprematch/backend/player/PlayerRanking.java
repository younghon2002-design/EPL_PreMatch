package com.eplprematch.backend.player;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 선수 순위 한 행. points는 공격포인트(goals + assists)이며 FPL 포인트가 아니다.
 */
public record PlayerRanking(int rank, Integer id, String webName, String position, TeamSummary team, int goals,
		int assists, int points, int minutes) {

}
