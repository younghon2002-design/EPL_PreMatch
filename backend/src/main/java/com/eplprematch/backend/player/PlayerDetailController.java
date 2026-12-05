package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.match.Match;
import com.eplprematch.backend.match.MatchRepository;
import com.eplprematch.backend.match.MatchService;
import com.eplprematch.backend.player.PlayerShareService.Share;
import com.eplprematch.backend.player.PlayerShareService.TeamShares;
import com.eplprematch.backend.player.PlayerViews.Drawer;
import com.eplprematch.backend.player.PlayerViews.DrawerPlayer;
import com.eplprematch.backend.player.PlayerViews.Page;
import com.eplprematch.backend.player.PlayerViews.PagePlayer;
import com.eplprematch.backend.player.PlayerViews.SeasonStats;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;
import com.eplprematch.backend.transfer.CareerQuery;
import com.eplprematch.backend.transfer.TransferQuery;

@RestController
class PlayerDetailController {

	static final int RECENT_LIMIT = 5;

	static final int UPCOMING_LIMIT = 5;

	private final PlayerRepository players;

	private final PlayerMatchStatRepository stats;

	private final MatchRepository matches;

	private final MatchService matchService;

	private final TeamDirectory teams;

	private final AppProperties app;

	private final PlayerShareService shares;

	private final PlayerInfo info;

	private final TransferQuery transfers;

	private final CareerQuery careers;

	private final RatingQuery ratings;

	PlayerDetailController(PlayerRepository players, PlayerMatchStatRepository stats, MatchRepository matches,
			MatchService matchService, TeamDirectory teams, AppProperties app, PlayerShareService shares,
			PlayerInfo info, TransferQuery transfers, CareerQuery careers, RatingQuery ratings) {
		this.players = players;
		this.stats = stats;
		this.matches = matches;
		this.matchService = matchService;
		this.teams = teams;
		this.app = app;
		this.shares = shares;
		this.info = info;
		this.transfers = transfers;
		this.careers = careers;
		this.ratings = ratings;
	}

	/**
	 * 라인업 선수 서랍. 선수가 그 경기 두 팀 중 하나에 지금 소속이거나, 그 경기 기록이 두 팀 중 하나 소속으로 있어야 한다 (아니면 404).
	 */
	@GetMapping("/api/matches/{id}/players/{playerId}")
	Drawer drawer(@PathVariable int id, @PathVariable int playerId) {
		Match match = matches.findById(id)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Match " + id + " not found"));
		Player player = findPlayer(playerId);
		Optional<PlayerMatchStat> thisMatch = stats.findByPlayerIdAndMatchId(playerId, id);
		List<Integer> sides = List.of(match.getHomeTeamId(), match.getAwayTeamId());
		boolean inMatch = sides.contains(player.getTeamId())
				|| thisMatch.map((s) -> sides.contains(s.getTeamId())).orElse(false);
		if (!inMatch) {
			throw new ResponseStatusException(HttpStatus.NOT_FOUND,
					"Player " + playerId + " is not in match " + id);
		}
		Map<Integer, TeamSummary> teamById = teams.byId();
		Map<Integer, BigDecimal> ratingByMatch = ratings.forPlayer(player.getApifootballId());
		List<MatchLogEntry> recent = stats
			.findFinishedBefore(playerId, match.getKickoffAt(), PageRequest.of(0, RECENT_LIMIT))
			.stream()
			.map((row) -> MatchLogEntry.from(row, teamById, ratingByMatch))
			.toList();
		return new Drawer(
				new DrawerPlayer(player.getPlayerId(), player.getWebName(), player.getPosition(),
						teamById.get(player.getTeamId()), player.getStatus(), player.getNews(),
						player.getChanceOfPlayingNext(), player.getNameKo(), PlayerPhoto.url(player),
						player.getShirtNumber(), PlayerInfo.birthDate(player), info.age(player), player.getNationality(),
						player.getNationalityKo()),
				thisMatch.map(MatchStatLine::from).orElse(null), recent);
	}

	@GetMapping("/api/players/{id}")
	Page page(@PathVariable int id) {
		Player p = findPlayer(id);
		Map<Integer, TeamSummary> teamById = teams.byId();
		Map<Integer, BigDecimal> ratingByMatch = ratings.forPlayer(p.getApifootballId());
		List<MatchLogEntry> log = stats.findSeasonLog(id, (short) app.season())
			.stream()
			.map((row) -> MatchLogEntry.from(row, teamById, ratingByMatch))
			.toList();
		TeamShares teamShares = shares.forTeam(p.getTeamId());
		Share share = teamShares.of(p.getPlayerId());
		return new Page(
				new PagePlayer(p.getPlayerId(), p.getWebName(), p.getPosition(), teamById.get(p.getTeamId()),
						p.getStatus(), p.getNews(), p.getNewsAddedAt(), p.getChanceOfPlayingNext(), PlayerPhoto.url(p),
						share.attShare(), share.dfnShare(), shareRank(p, teamShares), p.getNameKo(), p.getShirtNumber(),
						PlayerInfo.birthDate(p), info.age(p), p.getNationality(), p.getNationalityKo()),
				SeasonStats.from(p, log), matchService.upcoming(p.getTeamId(), UPCOMING_LIMIT), log,
				transfers.forPlayer(p.getPlayerId(), teamById), careers.forPlayer(p.getPlayerId(), teamById));
	}

	/**
	 * 그 팀 스쿼드(u·n 제외, GK 포함) 안 비중 순서의 자리 (PlayerShareService.rank, keyPlayers와 같은 순서라 공동 순위가 없다.
	 * 1~6이면 keyPlayers에 있다). 그 팀 기록이 없거나(비중 둘 다 null) 선수가 스쿼드 밖이면 null
	 */
	private Integer shareRank(Player p, TeamShares teamShares) {
		if (teamShares.empty() || !PlayerStatus.inSquad(p)) {
			return null;
		}
		List<Player> ranked = PlayerShareService.rank(players.findByTeamIdOrderByMinutesDescWebNameAsc(p.getTeamId()),
				teamShares);
		for (int i = 0; i < ranked.size(); i++) {
			if (ranked.get(i).getPlayerId().equals(p.getPlayerId())) {
				return i + 1;
			}
		}
		return null;
	}

	private Player findPlayer(int playerId) {
		return players.findById(playerId)
			.orElseThrow(
					() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Player " + playerId + " not found"));
	}

}
