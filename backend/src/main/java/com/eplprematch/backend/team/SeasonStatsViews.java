package com.eplprematch.backend.team;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

/**
 * GET /api/teams/{id}/season-stats 응답 (SeasonStatsService). 규칙은 docs/api/conventions.md '팀 시즌 기록'.
 */
public final class SeasonStatsViews {

	private SeasonStatsViews() {
	}

	/**
	 * asOf는 리그 전체 대상 경기(이번 시즌 FINISHED·AWARDED, 점수 있음) 중 가장 늦은 킥오프(없으면 null). recent는 그 팀 대상 경기
	 * 최신순 최대 5개
	 */
	public record SeasonStats(TeamSummary team, Instant asOf, SeasonRecord record, Metrics metrics, Split home,
			Split away, List<RecentMatch> recent, TeamRating rating) {

	}

	/** 경기 결과로 센 시즌 성적. 이름은 순위표(StandingRow)와 같다. points = 3 × won + draw (승점 삭감 없음) */
	public record SeasonRecord(int played, int won, int draw, int lost, int points) {

	}

	/** 홈·원정 성적. xg는 통계가 있는 그 쪽 경기의 xG 합(소수 둘째 자리, 그런 경기가 없으면 null), xgMatches는 그 경기 수 */
	public record Split(int played, int won, int draw, int lost, int points, int goalsFor, int goalsAgainst,
			BigDecimal xg, int xgMatches) {

	}

	/** 항목 14개. 순서는 응답 JSON 순서다 */
	public record Metrics(Metric goalsFor, Metric goalsAgainst, Metric xg, Metric xga, Metric shots,
			Metric shotsOnTarget, Metric shotsAgainst, Metric possession, Metric passAccuracy, Metric corners,
			Metric fouls, Metric yellowCards, Metric redCards, Metric cleanSheets) {

	}

	/**
	 * value는 시즌 합(비율 항목은 시즌 %로 perMatch와 같다), perMatch는 경기당 값, leagueAvg는 값이 있는 팀들의 보이는 값(perMatch)
	 * 단순 평균, rank는 그 값의 공동 순위(1, 1, 3). matches는 실제로 쓴 경기 수이고 0이면 value·perMatch·rank가 null이다
	 */
	public record Metric(BigDecimal value, BigDecimal perMatch, BigDecimal leagueAvg, Integer rank,
			boolean lowerIsBetter, int matches) {

	}

	/** venue HOME|AWAY, result W|D|L */
	public record RecentMatch(Integer matchId, TeamSummary opponent, String venue, int goalsFor, int goalsAgainst,
			String result, Instant kickoffAt) {

	}

	/**
	 * API-Football 선수 평점으로 낸 팀 평점. value는 (경기, 팀)마다 평점 평균을 낸 뒤 그 평균들의 평균(소수 둘째 자리), ratedMatches는 그
	 * 경기 수. leagueAvg·rank는 Metric과 같은 규칙. top은 선수 페이지 averageRating이 높은 이 팀 선수 최대 3명
	 */
	public record TeamRating(BigDecimal value, int ratedMatches, BigDecimal leagueAvg, Integer rank,
			List<TopRated> top) {

	}

	/** rating·ratedMatches는 선수 페이지 seasonStats의 averageRating·ratedMatches와 같은 값 */
	public record TopRated(RatedPlayer player, BigDecimal rating, int ratedMatches) {

	}

	/** 선수 요약 (선수 검색과 같은 모양) */
	public record RatedPlayer(Integer id, String webName, String nameKo, String position, TeamSummary team,
			String photoUrl) {

	}

}
