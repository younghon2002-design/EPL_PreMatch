package com.eplprematch.backend.match;

import java.util.List;

import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;

import com.eplprematch.backend.match.MatchDetail.HeadToHead;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 경기 상세의 최근 맞대결(headToHead).
 */
@Service
class HeadToHeadService {

	static final int LIMIT = 5;

	private final MatchRepository matches;

	private final MatchService matchService;

	HeadToHeadService(MatchRepository matches, MatchService matchService) {
		this.matches = matches;
		this.matchService = matchService;
	}

	HeadToHead forMatch(Match m) {
		List<MatchSummary> rows = matchService.summarize(matches.findHeadToHead(m.getHomeTeamId(),
				m.getAwayTeamId(), m.getKickoffAt(), PageRequest.of(0, LIMIT)));
		return count(rows, m.getHomeTeamId());
	}

	/** homeWins·awayWins는 이 경기의 홈팀 기준(과거 경기의 홈·원정과 무관) */
	static HeadToHead count(List<MatchSummary> rows, Integer homeTeamId) {
		int homeWins = 0;
		int draws = 0;
		int awayWins = 0;
		for (MatchSummary r : rows) {
			Outcome o = Outcome.of(r.homeScore(), r.awayScore());
			if (o == null) {
				continue;
			}
			if (o == Outcome.DRAW) {
				draws++;
				continue;
			}
			TeamSummary winner = (o == Outcome.HOME) ? r.home() : r.away();
			if (homeTeamId.equals(winner.id())) {
				homeWins++;
			}
			else {
				awayWins++;
			}
		}
		return new HeadToHead(rows, homeWins, draws, awayWins);
	}

}
