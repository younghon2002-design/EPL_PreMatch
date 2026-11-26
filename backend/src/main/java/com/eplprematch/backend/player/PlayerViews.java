package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 라인업 선수 서랍과 선수 페이지 응답.
 */
public final class PlayerViews {

	private PlayerViews() {
	}

	/** GET /api/matches/{id}/players/{playerId}. thisMatch는 그 경기 기록이 없으면 null */
	public record Drawer(DrawerPlayer player, MatchStatLine thisMatch, List<MatchLogEntry> recent) {

	}

	public record DrawerPlayer(Integer id, String webName, String position, TeamSummary team, String status,
			String news, Short chanceOfPlayingNext) {

	}

	/** GET /api/players/{id} */
	public record Page(PagePlayer player, SeasonStats seasonStats, List<MatchSummary> upcoming,
			List<MatchLogEntry> matchLog) {

	}

	/**
	 * photoUrl은 API-Football 사진 주소(짝이 없으면 null, PlayerPhoto). attShare·dfnShare는 지금 소속 팀의 비중
	 * (PlayerShareService, 🔸 잠정 정의), shareRank는 그 팀 스쿼드(status u·n 제외) 안 attShare 공동 순위(1, 1, 3). 비중이
	 * null이거나 선수가 스쿼드 밖(u·n)이면 null
	 */
	public record PagePlayer(Integer id, String webName, String position, TeamSummary team, String status,
			String news, Instant newsAddedAt, Short chanceOfPlayingNext, String photoUrl, Double attShare,
			Double dfnShare, Integer shareRank) {

	}

	/**
	 * players 테이블의 시즌 누적. appearances만 이번 시즌 player_match_stats 행 수(= matchLog 길이)다: 0분 기록은 저장하지
	 * 않으므로 출전 경기 수와 같다(5단계)
	 */
	public record SeasonStats(int appearances, int minutes, int starts, int goals, int assists, int cleanSheets,
			int yellowCards, int redCards, int saves, BigDecimal xg, BigDecimal xa) {

		static SeasonStats from(Player p, int appearances) {
			return new SeasonStats(appearances, p.getMinutes(), p.getStarts(), p.getGoals(), p.getAssists(),
					p.getCleanSheets(), p.getYellowCards(), p.getRedCards(), p.getSaves(), p.getXg(), p.getXa());
		}

	}

}
