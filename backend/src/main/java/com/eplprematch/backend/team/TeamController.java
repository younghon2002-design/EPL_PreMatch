package com.eplprematch.backend.team;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.common.ItemsResponse;
import com.eplprematch.backend.match.MatchService;
import com.eplprematch.backend.player.Player;
import com.eplprematch.backend.player.PlayerInfo;
import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.player.PlayerRepository;
import com.eplprematch.backend.player.PlayerShareService;
import com.eplprematch.backend.player.PlayerShareService.TeamShares;
import com.eplprematch.backend.player.PlayerStatus;
import com.eplprematch.backend.player.UnavailablePlayer;
import com.eplprematch.backend.transfer.TransferQuery;
import com.eplprematch.backend.team.TeamDetail.Squad;
import com.eplprematch.backend.team.TeamDetail.SquadPlayer;

@RestController
class TeamController {

	static final int UPCOMING_LIMIT = 5;

	private final TeamRepository teams;

	private final TeamDirectory directory;

	private final PlayerRepository players;

	private final MatchService matches;

	private final StartingXiCalculator startingXi;

	private final PlayerShareService shares;

	private final KeyPlayerCalculator keyPlayers;

	private final PlayerInfo info;

	private final TransferQuery transfers;

	TeamController(TeamRepository teams, TeamDirectory directory, PlayerRepository players, MatchService matches,
			StartingXiCalculator startingXi, PlayerShareService shares, KeyPlayerCalculator keyPlayers,
			PlayerInfo info, TransferQuery transfers) {
		this.teams = teams;
		this.directory = directory;
		this.players = players;
		this.matches = matches;
		this.startingXi = startingXi;
		this.shares = shares;
		this.keyPlayers = keyPlayers;
		this.info = info;
		this.transfers = transfers;
	}

	@GetMapping("/api/teams")
	ItemsResponse<TeamSummary> list() {
		return new ItemsResponse<>(directory.all());
	}

	@GetMapping("/api/teams/{id}")
	TeamDetail detail(@PathVariable int id) {
		Team team = teams.findById(id)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Team " + id + " not found"));
		List<Player> roster = players.findByTeamIdOrderByMinutesDescWebNameAsc(id);
		List<Player> squad = roster.stream().filter(PlayerStatus::inSquad).toList();
		TeamShares teamShares = shares.forTeam(id);
		List<UnavailablePlayer> unavailable = roster.stream()
			.filter(PlayerStatus::unavailable)
			.map((p) -> UnavailablePlayer.from(p, teamShares))
			.toList();
		return new TeamDetail(TeamSummary.from(team), startingXi.calculate(id, roster),
				new Squad(byPosition(squad, "GKP"), byPosition(squad, "DEF"), byPosition(squad, "MID"),
						byPosition(squad, "FWD")),
				unavailable, matches.upcoming(id, UPCOMING_LIMIT), keyPlayers.select(roster, teamShares),
				transfers.forTeam(id, directory.byId()));
	}

	private List<SquadPlayer> byPosition(List<Player> squad, String position) {
		return squad.stream()
			.filter((p) -> position.equals(p.getPosition()))
			.map((p) -> new SquadPlayer(p.getPlayerId(), p.getWebName(), p.getPosition(), p.getStatus(),
					p.getChanceOfPlayingNext(), p.getStarts(), p.getMinutes(), p.getNameKo(), PlayerPhoto.url(p),
					p.getShirtNumber(), PlayerInfo.birthDate(p), info.age(p), p.getNationality(), p.getNationalityKo()))
			.toList();
	}

}
