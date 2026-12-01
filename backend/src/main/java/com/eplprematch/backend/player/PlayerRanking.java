package com.eplprematch.backend.player;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 선수 순위 한 행. points는 공격포인트(goals + assists)이며 FPL 포인트가 아니다.
 * rank는 공동 순위(정렬 기준값이 같으면 같은 rank, 다음 rank는 그 인원만큼 건너뜀: 1, 1, 3).
 * nameKo·photoUrl은 12-1 선수 정보.
 */
public record PlayerRanking(int rank, Integer id, String webName, String position, TeamSummary team, int goals,
		int assists, int points, int minutes, String nameKo, String photoUrl) {

}
