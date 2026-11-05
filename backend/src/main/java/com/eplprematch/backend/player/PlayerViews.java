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

	public record PagePlayer(Integer id, String webName, String position, TeamSummary team, String status,
			String news, Instant newsAddedAt, Short chanceOfPlayingNext) {

	}

	/** players 테이블의 시즌 누적 */
	public record SeasonStats(int minutes, int starts, int goals, int assists, int cleanSheets, int yellowCards,
			int redCards, int saves, BigDecimal xg, BigDecimal xa) {

		static SeasonStats from(Player p) {
			return new SeasonStats(p.getMinutes(), p.getStarts(), p.getGoals(), p.getAssists(), p.getCleanSheets(),
					p.getYellowCards(), p.getRedCards(), p.getSaves(), p.getXg(), p.getXa());
		}

	}

}
