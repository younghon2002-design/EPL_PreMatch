package com.eplprematch.backend.match;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.match.MatchDetail.Comparison;
import com.eplprematch.backend.match.MatchDetail.HeadToHead;
import com.eplprematch.backend.match.MatchDetail.MatchInfo;
import com.eplprematch.backend.match.MatchDetail.Result;
import com.eplprematch.backend.match.MatchDetail.Scorer;
import com.eplprematch.backend.match.MatchDetail.Sides;
import com.eplprematch.backend.match.MatchDetail.Stats;
import com.eplprematch.backend.match.MatchDetail.VoteView;
import com.eplprematch.backend.player.Player;
import com.eplprematch.backend.player.PlayerMatchStatRepository;
import com.eplprematch.backend.player.PlayerMatchStatRepository.ScorerRow;
import com.eplprematch.backend.player.PlayerRepository;
import com.eplprematch.backend.player.PlayerShareService;
import com.eplprematch.backend.player.PlayerShareService.TeamShares;
import com.eplprematch.backend.player.PlayerStatus;
import com.eplprematch.backend.player.UnavailablePlayer;
import com.eplprematch.backend.prediction.AccuracyService;
import com.eplprematch.backend.standing.Standing;
import com.eplprematch.backend.standing.StandingRepository;
import com.eplprematch.backend.standing.StandingRow;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;
import com.eplprematch.backend.vote.VoteCount;
import com.eplprematch.backend.vote.VoteCountRepository;
import com.eplprematch.backend.vote.VoteService;
import com.eplprematch.backend.vote.VoteTotals;

/**
 * 경기 상세. 각 부분을 한 번씩 조회해 붙이므로 쿼리 수는 데이터 양과 무관하게 일정하다.
 */
@Service
public class MatchDetailService {

	static final int HEAD_TO_HEAD_LIMIT = 5;

	private final MatchRepository matches;

	private final MatchService matchService;

	private final MatchStatRepository matchStats;

	private final PlayerMatchStatRepository playerStats;

	private final PlayerRepository players;

	private final StandingRepository standings;

	private final VoteCountRepository votes;

	private final AccuracyService accuracy;

	private final TeamDirectory teams;

	private final PredictionHistoryService history;

	private final PlayerShareService shares;

	MatchDetailService(MatchRepository matches, MatchService matchService, MatchStatRepository matchStats, PlayerMatchStatRepository playerStats, PlayerRepository players,
			StandingRepository standings, VoteCountRepository votes, AccuracyService accuracy,
			TeamDirectory teams, PredictionHistoryService history, PlayerShareService shares) {
		this.matches = matches;
		this.matchService = matchService;
		this.matchStats = matchStats;
		this.playerStats = playerStats;
		this.players = players;
		this.standings = standings;
		this.votes = votes;
		this.accuracy = accuracy;
		this.teams = teams;
		this.history = history;
		this.shares = shares;
	}

	public MatchDetail detail(int id) {
		Match m = matches.findById(id)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Match " + id + " not found"));
		Integer home = m.getHomeTeamId();
		Integer away = m.getAwayTeamId();
		Map<Integer, TeamSummary> teamById = teams.byId();

		MatchInfo info = MatchInfo.of(matchService.summarize(List.of(m)).get(0), m.getUpdatedAt());
		VoteCount voteCount = votes.findById(id).orElse(null);
		VoteTotals totals = VoteTotals.of(voteCount);
		VoteView vote = new VoteView(totals.home(), totals.draw(), totals.away(), totals.total(),
				VoteService.isOpen(m, Instant.now()));
		return new MatchDetail(info, history.forMatch(id, info.prediction()), scorers(id, home, away),
				comparison(m, teamById), headToHead(m),
				unavailable(home, away), stats(id), accuracy.seasonAccuracy(), vote, result(m, info.prediction(), totals));
	}

	private Sides<List<Scorer>> scorers(int matchId, Integer home, Integer away) {
		List<Scorer> homeScorers = new ArrayList<>();
		List<Scorer> awayScorers = new ArrayList<>();
		for (ScorerRow row : playerStats.findScorers(matchId)) {
			Scorer scorer = new Scorer(row.playerId(), row.webName(), row.goals());
			if (home.equals(row.teamId())) {
				homeScorers.add(scorer);
			}
			else if (away.equals(row.teamId())) {
				awayScorers.add(scorer);
			}
		}
		return new Sides<>(homeScorers, awayScorers);
	}

	private Comparison comparison(Match m, Map<Integer, TeamSummary> teamById) {
		Map<Integer, Standing> byTeam = standings
			.findBySeasonAndTeamIdIn(m.getSeason(), List.of(m.getHomeTeamId(), m.getAwayTeamId()))
			.stream()
			.collect(Collectors.toMap(Standing::getTeamId, Function.identity()));
		if (byTeam.isEmpty()) {
			return null;
		}
		return new Comparison(row(byTeam.get(m.getHomeTeamId()), teamById),
				row(byTeam.get(m.getAwayTeamId()), teamById));
	}

	private static StandingRow row(Standing s, Map<Integer, TeamSummary> teamById) {
		return (s != null) ? StandingRow.from(s, teamById.get(s.getTeamId())) : null;
	}

	private HeadToHead headToHead(Match m) {
		List<Match> past = matches.findHeadToHead(m.getHomeTeamId(), m.getAwayTeamId(), m.getKickoffAt(),
				PageRequest.of(0, HEAD_TO_HEAD_LIMIT));
		int homeWins = 0;
		int draws = 0;
		int awayWins = 0;
		for (Match p : past) {
			Outcome o = Outcome.of(p.getHomeScore(), p.getAwayScore());
			if (o == null) {
				continue;
			}
			if (o == Outcome.DRAW) {
				draws++;
				continue;
			}
			Integer winner = (o == Outcome.HOME) ? p.getHomeTeamId() : p.getAwayTeamId();
			if (winner.equals(m.getHomeTeamId())) {
				homeWins++;
			}
			else {
				awayWins++;
			}
		}
		return new HeadToHead(matchService.summarize(past), homeWins, draws, awayWins);
	}

	private Sides<List<UnavailablePlayer>> unavailable(Integer home, Integer away) {
		List<Player> rows = players.findByTeamIdInAndStatusInOrderByMinutesDescWebNameAsc(List.of(home, away),
				PlayerStatus.UNAVAILABLE);
		TeamShares homeShares = shares.forTeam(home);
		TeamShares awayShares = shares.forTeam(away);
		return new Sides<>(
				rows.stream()
					.filter((p) -> home.equals(p.getTeamId()))
					.map((p) -> UnavailablePlayer.from(p, homeShares))
					.toList(),
				rows.stream()
					.filter((p) -> away.equals(p.getTeamId()))
					.map((p) -> UnavailablePlayer.from(p, awayShares))
					.toList());
	}

	private Stats stats(int matchId) {
		return matchStats.findById(matchId)
			.map((s) -> new Stats(s.getHomeStats(), s.getAwayStats(), s.getFetchedAt()))
			.orElse(null);
	}

	// AI 판정은 사용자가 실제로 본 표시용 예측으로 한다
	private static Result result(Match m, DisplayPrediction prediction, VoteTotals votes) {
		if (!"FINISHED".equals(m.getStatus())) {
			return null;
		}
		Outcome actual = Outcome.of(m.getHomeScore(), m.getAwayScore());
		if (actual == null) {
			return null;
		}
		Outcome aiPick = (prediction != null)
				? Outcome.mostLikely(prediction.pHome(), prediction.pDraw(), prediction.pAway()) : null;
		String fanPick = Outcome.fanPick(votes.home(), votes.draw(), votes.away());
		Boolean fanHit = (fanPick != null && !Outcome.SPLIT.equals(fanPick)) ? fanPick.equals(actual.name()) : null;
		return new Result(actual, aiPick, (aiPick != null) ? aiPick == actual : null, fanPick, fanHit);
	}

}
