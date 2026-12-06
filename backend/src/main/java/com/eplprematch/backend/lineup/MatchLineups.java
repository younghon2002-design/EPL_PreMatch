package com.eplprematch.backend.lineup;

import java.math.BigDecimal;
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
	 * webName·position은 players 테이블 값(그 선수가 없으면 null). grid는 API-Football 경기장 위치 "행:열"(행 1 = 골키퍼, 열 1 =
	 * 그 팀의 왼쪽)로 official·actual에만 있고, predicted이거나 값이 없는 행은 null. inPredicted는 official·actual일 때 같은 경기
	 * predicted에 있었는지, predicted 자체이거나 predicted가 없거나 매핑에 실패한 자리(id null)면 null.
	 * nameKo·photoUrl·shirtNumber는 12-1 선수 정보(players 값이라 없는 선수면 null). shirtNumber는 API-Football 팀 명단의 번호다.
	 * rating은 그 경기 API-Football 평점(V17). 선수의 apifootball_id(사진과 같은 키)로 찾는다: 짝이 없는 자리·평점이 없는 선수는 null
	 */
	public record LineupPlayer(Integer id, String webName, String position, String line, Integer order, String grid,
			String badge, Boolean inPredicted, String nameKo, String photoUrl, Short shirtNumber, BigDecimal rating) {

	}

}
