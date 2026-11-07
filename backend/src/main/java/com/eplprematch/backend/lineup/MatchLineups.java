package com.eplprematch.backend.lineup;

import java.util.List;

import com.eplprematch.backend.team.TeamSummary;

/**
 * GET /api/matches/{id}/lineups. 라인업이 없는 팀은 null.
 */
public record MatchLineups(TeamLineup home, TeamLineup away) {

	/**
	 * 보여줄 단계 하나(actual → official → predicted 중 있는 것)와 그 팀에 있는 단계 목록(available, predicted → official →
	 * actual 순). formation은 official·actual에만 있고 predicted는 항상 null (기획서 6-1절).
	 */
	public record TeamLineup(TeamSummary team, String kind, String formation, String method, Short hitCount,
			List<String> available, List<LineupPlayer> players) {

	}

	/**
	 * webName·position은 players 테이블 값(그 선수가 없으면 null). inPredicted는 official·actual일 때 같은 경기 predicted에 있었는지,
	 * predicted 자체이거나 predicted가 없으면 null.
	 */
	public record LineupPlayer(Integer id, String webName, String position, String line, Integer order, String badge,
			Boolean inPredicted) {

	}

}
