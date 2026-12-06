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
	 * actual 순). formation은 API-Football 포메이션 이름: official·actual은 그 경기 값, predicted는 기준 경기 실제 라인업에서
	 * 11명 자리를 모두 물려받았을 때만 그 경기 값이고 아니면 null (12-06).
	 */
	public record TeamLineup(TeamSummary team, String kind, String formation, String method, Short hitCount,
			List<String> available, List<LineupPlayer> players) {

	}

	/**
	 * webName·position은 players 테이블 값(그 선수가 없으면 null). grid는 API-Football 경기장 위치 "행:열"(행 1 = 골키퍼, 열 1 =
	 * 그 팀의 왼쪽). predicted는 11명 모두 물려받았을 때만 있고, 값이 없는 행은 null. inPredicted는 official·actual일 때 같은 경기
	 * predicted에 있었는지, predicted 자체이거나 predicted가 없거나 매핑에 실패한 자리(id null)면 null.
	 * nameKo·photoUrl·shirtNumber는 12-1 선수 정보(players 값이라 없는 선수면 null). shirtNumber는 API-Football 팀 명단의 번호다.
	 * rating은 그 경기 API-Football 평점(V17). 선수의 apifootball_id(사진과 같은 키)로 찾는다: 짝이 없는 자리·평점이 없는 선수는 null
	 */
	public record LineupPlayer(Integer id, String webName, String position, String line, Integer order, String grid,
			String badge, Boolean inPredicted, String nameKo, String photoUrl, Short shirtNumber, BigDecimal rating) {

	}

}
