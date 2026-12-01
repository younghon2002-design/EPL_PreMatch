package com.eplprematch.backend.match;

import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;

import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;

import com.eplprematch.backend.match.FdukResultQuery.PastResult;
import com.eplprematch.backend.match.MatchDetail.HeadToHead;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 경기 상세의 최근 맞대결(headToHead). 출처를 시즌으로 나눈다: 이 경기 시즌은 matches, 그 전 시즌은 fduk_results. 두 출처에서
 * 각각 최대 5개를 읽어 합친 뒤 최신순 5개.
 * <ul>
 * <li>matches: 이 경기 시즌, 킥오프 이전 FINISHED. 경기 요약 그대로(id·matchday·표시용 예측 있음)</li>
 * <li>fduk_results: season &lt; 이 경기 시즌, match_date(영국 날짜) &lt; 이 경기 킥오프의 영국 날짜. id·matchday·prediction은
 * null, kickoffAt은 match_date 00:00Z(시각은 의미 없음)</li>
 * </ul>
 * 2025/26 경기는 두 표에 다 있지만 fduk_results 쪽을 쓴다. 그 시즌 순위는 적재하지 않아 matches 행으로 링크해도 경기 상세가 빈
 * 화면이고, 지난 시즌 화면은 MVP 범위 밖이다(PLAN 11-09).
 */
@Service
class HeadToHeadService {

	static final int LIMIT = 5;

	/** fduk_results.match_date는 CSV의 영국 날짜다 */
	static final ZoneId UK = ZoneId.of("Europe/London");

	private static final Comparator<MatchSummary> LATEST_FIRST = Comparator.comparing(MatchSummary::kickoffAt)
		.reversed();

	private final MatchRepository matches;

	private final MatchService matchService;

	private final FdukResultQuery fduk;

	HeadToHeadService(MatchRepository matches, MatchService matchService, FdukResultQuery fduk) {
		this.matches = matches;
		this.matchService = matchService;
		this.fduk = fduk;
	}

	HeadToHead forMatch(Match m, Map<Integer, TeamSummary> teamById) {
		Integer home = m.getHomeTeamId();
		Integer away = m.getAwayTeamId();
		List<MatchSummary> current = matchService.summarize(
				matches.findHeadToHead(m.getSeason(), home, away, m.getKickoffAt(), PageRequest.of(0, LIMIT)));
		LocalDate before = LocalDate.ofInstant(m.getKickoffAt(), UK);
		List<MatchSummary> past = fduk.headToHead(home, away, m.getSeason(), before, LIMIT)
			.stream()
			.map((r) -> summary(r, teamById))
			.toList();
		// 정렬은 안정적이라 같은 시각이면 matches 행(이미 킥오프·id 내림차순)이 앞에 남는다
		List<MatchSummary> rows = Stream.concat(current.stream(), past.stream())
			.sorted(LATEST_FIRST)
			.limit(LIMIT)
			.toList();
		return count(rows, home);
	}

	private static MatchSummary summary(PastResult r, Map<Integer, TeamSummary> teamById) {
		return new MatchSummary(null, r.season(), null, r.matchDate().atStartOfDay(ZoneOffset.UTC).toInstant(),
				"FINISHED", teamById.get(r.homeTeamId()), teamById.get(r.awayTeamId()), r.homeScore(),
				r.awayScore(), null);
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
