package com.eplprematch.backend.lineup;

import java.math.BigDecimal;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.lineup.Lineup.Slot;
import com.eplprematch.backend.lineup.MatchLineups.LineupPlayer;
import com.eplprematch.backend.lineup.MatchLineups.TeamLineup;
import com.eplprematch.backend.match.Match;
import com.eplprematch.backend.match.MatchRepository;
import com.eplprematch.backend.player.Player;
import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.player.PlayerRepository;
import com.eplprematch.backend.player.RatingQuery;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 라인업 3단계(기획서 6-1절): 예상(predicted) → 공식(official) → 실제(actual). 보여줄 단계는 뒤 단계가 우선이다. 쿼리는 경기·라인업·선수·팀·
 * 평점(V17) 각 1번.
 */
@RestController
class LineupController {

	/** 단계 순서 (available의 순서) */
	static final List<String> STAGES = List.of("predicted", "official", "actual");

	private static final List<String> LINES = List.of("GKP", "DEF", "MID", "FWD");

	private final MatchRepository matches;

	private final LineupRepository lineups;

	private final PlayerRepository players;

	private final TeamDirectory teams;

	private final RatingQuery ratings;

	LineupController(MatchRepository matches, LineupRepository lineups, PlayerRepository players,
			TeamDirectory teams, RatingQuery ratings) {
		this.matches = matches;
		this.lineups = lineups;
		this.players = players;
		this.teams = teams;
		this.ratings = ratings;
	}

	@GetMapping("/api/matches/{id}/lineups")
	MatchLineups lineups(@PathVariable int id) {
		Match match = matches.findById(id)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Match " + id + " not found"));
		List<Lineup> rows = lineups.findByMatchId(id);
		if (rows.isEmpty()) {
			return new MatchLineups(null, null);
		}
		Set<Integer> playerIds = rows.stream()
			.flatMap((l) -> l.getPlayers().stream())
			.map(Slot::playerId)
			.filter(Objects::nonNull)
			.collect(Collectors.toSet());
		Map<Integer, Player> playerById = players.findAllById(playerIds)
			.stream()
			.collect(Collectors.toMap(Player::getPlayerId, Function.identity()));
		Map<Integer, TeamSummary> teamById = teams.byId();
		Map<Integer, BigDecimal> ratingByApiId = ratings.forMatch(id);
		return new MatchLineups(teamLineup(match.getHomeTeamId(), rows, playerById, teamById, ratingByApiId),
				teamLineup(match.getAwayTeamId(), rows, playerById, teamById, ratingByApiId));
	}

	private static TeamLineup teamLineup(Integer teamId, List<Lineup> rows, Map<Integer, Player> playerById,
			Map<Integer, TeamSummary> teamById, Map<Integer, BigDecimal> ratingByApiId) {
		Map<String, Lineup> byKind = rows.stream()
			.filter((l) -> teamId.equals(l.getTeamId()))
			.collect(Collectors.toMap(Lineup::getKind, Function.identity()));
		if (byKind.isEmpty()) {
			return null;
		}
		List<String> available = STAGES.stream().filter(byKind::containsKey).toList();
		Lineup shown = byKind.get(available.get(available.size() - 1));
		Lineup predicted = byKind.get("predicted");
		Set<Integer> predictedIds = (predicted != null && shown != predicted) ? predicted.getPlayers()
			.stream()
			.map(Slot::playerId)
			.filter(Objects::nonNull)
			.collect(Collectors.toSet()) : null;
		// 포메이션 이름과 경기장 위치(grid)는 API-Football 공식·실제 선발에만 (기획서 6-1절). 예상 선발은 DB 값과 무관하게 null
		boolean fromApiFootball = !"predicted".equals(shown.getKind());
		List<LineupPlayer> lineupPlayers = shown.getPlayers()
			.stream()
			.sorted(Comparator.comparingInt((Slot s) -> lineIndex(s.line()))
				.thenComparing(Slot::order, Comparator.nullsLast(Comparator.naturalOrder())))
			.map((s) -> {
				Player p = playerById.get(s.playerId());
				// 매핑에 실패한 자리(player_id null)는 예상 선발에 있었는지 알 수 없으므로 null
				Boolean inPredicted = (predictedIds != null && s.playerId() != null)
						? predictedIds.contains(s.playerId()) : null;
				// 평점은 사진과 같은 짝(players.apifootball_id)으로 찾는다 (자리의 API-Football id는 쓰지 않는다)
				BigDecimal rating = (p != null && p.getApifootballId() != null)
						? ratingByApiId.get(p.getApifootballId()) : null;
				return new LineupPlayer(s.playerId(), (p != null) ? p.getWebName() : null,
						(p != null) ? p.getPosition() : null, s.line(), s.order(), fromApiFootball ? s.grid() : null,
						s.badge(), inPredicted, (p != null) ? p.getNameKo() : null,
						(p != null) ? PlayerPhoto.url(p) : null, (p != null) ? p.getShirtNumber() : null, rating);
			})
			.toList();
		String formation = fromApiFootball ? shown.getFormation() : null;
		return new TeamLineup(teamById.get(teamId), shown.getKind(), formation, shown.getMethod(),
				shown.getHitCount(), available, lineupPlayers);
	}

	private static int lineIndex(String line) {
		int i = LINES.indexOf(line);
		return (i >= 0) ? i : LINES.size();
	}

}
