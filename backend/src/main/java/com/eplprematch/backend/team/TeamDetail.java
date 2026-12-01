package com.eplprematch.backend.team;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.player.UnavailablePlayer;
import com.eplprematch.backend.transfer.TransferViews.TeamTransfers;

/**
 * 팀 상세. startingXI 규칙은 StartingXiCalculator. transfers는 12-1 위키백과 이적(가장 최근 창, 적재된 이적이 없으면 null)
 */
public record TeamDetail(TeamSummary team, StartingXi startingXI, Squad squad, List<UnavailablePlayer> unavailable,
		List<MatchSummary> upcomingMatches, List<KeyPlayer> keyPlayers, TeamTransfers transfers) {

	/** 포지션별 스쿼드(status u·n 제외). 각 목록은 출전 시간 많은 순, 같으면 이름순 */
	public record Squad(List<SquadPlayer> gkp, List<SquadPlayer> def, List<SquadPlayer> mid, List<SquadPlayer> fwd) {

	}

	/** nameKo 이하는 12-1 선수 정보 (선수 페이지 player와 같은 규칙) */
	public record SquadPlayer(Integer id, String webName, String position, String status, Short chanceOfPlayingNext,
			Short starts, Integer minutes, String nameKo, String photoUrl, Short shirtNumber, LocalDate birthDate,
			Integer age, String nationality, String nationalityKo) {

	}

	/**
	 * 핵심 선수 (KeyPlayerCalculator). position·status는 FPL 코드 그대로(GKP…, a…). xg·xa는 그 팀 소속 경기 합(기록이 없으면
	 * null), attShare·dfnShare는 PlayerShareService(🔸 잠정 정의), photoUrl은 API-Football 사진(짝이 없으면 null)
	 */
	public record KeyPlayer(Integer id, String webName, String position, String status, Short chanceOfPlayingNext,
			BigDecimal xg, BigDecimal xa, Double attShare, Double dfnShare, String photoUrl, String nameKo) {

	}

}
