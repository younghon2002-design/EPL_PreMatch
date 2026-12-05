package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Objects;

import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.team.TeamSummary;
import com.eplprematch.backend.transfer.CareerQuery.CareerEntry;
import com.eplprematch.backend.transfer.TransferViews.PlayerTransfer;

/**
 * 라인업 선수 서랍과 선수 페이지 응답.
 */
public final class PlayerViews {

	private PlayerViews() {
	}

	/** GET /api/matches/{id}/players/{playerId}. thisMatch는 그 경기 기록이 없으면 null */
	public record Drawer(DrawerPlayer player, MatchStatLine thisMatch, List<MatchLogEntry> recent) {

	}

	/**
	 * 12-1 선수 정보: nameKo(한글 사전, 없으면 null), photoUrl(PlayerPhoto), shirtNumber(API-Football 팀 명단), birthDate·age
	 * (PlayerInfo, KST 오늘 만 나이), nationality(football-data 영어 원문)·nationalityKo(국적 사전)
	 */
	public record DrawerPlayer(Integer id, String webName, String position, TeamSummary team, String status,
			String news, Short chanceOfPlayingNext, String nameKo, String photoUrl, Short shirtNumber,
			LocalDate birthDate, Integer age, String nationality, String nationalityKo) {

	}

	/**
	 * GET /api/players/{id}. transfers는 12-1 위키백과 이적(최신순, 없으면 []), career는 위키데이터 경력(CareerQuery, 짝이 없으면
	 * [])
	 */
	public record Page(PagePlayer player, SeasonStats seasonStats, List<MatchSummary> upcoming,
			List<MatchLogEntry> matchLog, List<PlayerTransfer> transfers, List<CareerEntry> career) {

	}

	/**
	 * photoUrl은 API-Football 사진 주소(짝이 없으면 null, PlayerPhoto). attShare·dfnShare는 지금 소속 팀의 비중
	 * (PlayerShareService, 🔸 잠정 정의), shareRank는 그 팀 스쿼드(status u·n 제외) 안 attShare 공동 순위(1, 1, 3). 비중이
	 * null이거나 선수가 스쿼드 밖(u·n)이면 null. nameKo 이하는 12-1 선수 정보(DrawerPlayer와 같다)
	 */
	public record PagePlayer(Integer id, String webName, String position, TeamSummary team, String status,
			String news, Instant newsAddedAt, Short chanceOfPlayingNext, String photoUrl, Double attShare,
			Double dfnShare, Integer shareRank, String nameKo, Short shirtNumber, LocalDate birthDate, Integer age,
			String nationality, String nationalityKo) {

	}

	/**
	 * players 테이블의 시즌 누적. appearances·averageRating·ratedMatches만 matchLog에서 센다. appearances는 이번 시즌
	 * player_match_stats 행 수(= matchLog 길이)다: 0분 기록은 저장하지 않으므로 출전 경기 수와 같다(5단계).
	 * averageRating은 matchLog 평점 중 null이 아닌 것의 단순 평균(소수 둘째 자리 HALF_UP, 없으면 null), ratedMatches는 그
	 * 경기 수 (V17)
	 */
	public record SeasonStats(int appearances, int minutes, int starts, int goals, int assists, int cleanSheets,
			int yellowCards, int redCards, int saves, BigDecimal xg, BigDecimal xa, BigDecimal averageRating,
			int ratedMatches) {

		static SeasonStats from(Player p, List<MatchLogEntry> log) {
			List<BigDecimal> ratings = log.stream().map(MatchLogEntry::rating).toList();
			return new SeasonStats(log.size(), p.getMinutes(), p.getStarts(), p.getGoals(), p.getAssists(),
					p.getCleanSheets(), p.getYellowCards(), p.getRedCards(), p.getSaves(), p.getXg(), p.getXa(),
					RatingQuery.average(ratings), (int) ratings.stream().filter(Objects::nonNull).count());
		}

	}

}
