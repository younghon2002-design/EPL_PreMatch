package com.eplprematch.backend.team;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.function.Function;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.match.MatchStatValues;
import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.player.RatingQuery;
import com.eplprematch.backend.team.SeasonStatsQuery.Game;
import com.eplprematch.backend.team.SeasonStatsQuery.MatchRating;
import com.eplprematch.backend.team.SeasonStatsQuery.PlayerRating;
import com.eplprematch.backend.team.SeasonStatsViews.Metric;
import com.eplprematch.backend.team.SeasonStatsViews.Metrics;
import com.eplprematch.backend.team.SeasonStatsViews.RatedPlayer;
import com.eplprematch.backend.team.SeasonStatsViews.RecentMatch;
import com.eplprematch.backend.team.SeasonStatsViews.SeasonRecord;
import com.eplprematch.backend.team.SeasonStatsViews.SeasonStats;
import com.eplprematch.backend.team.SeasonStatsViews.Split;
import com.eplprematch.backend.team.SeasonStatsViews.TeamRating;
import com.eplprematch.backend.team.SeasonStatsViews.TopRated;

/**
 * 팀 시즌 기록 (GET /api/teams/{id}/season-stats). 요청마다 리그 전체(대상 경기가 있는 팀)를 계산해 순위·리그 평균을 낸다. 캐시 없음.
 * <ul>
 * <li>대상 경기: 이번 시즌 FINISHED·AWARDED이고 두 점수가 다 있는 경기 (SeasonStatsQuery). 성적·홈·원정·득실·클린시트·최근 경기는
 * 점수로, 나머지 통계 항목은 match_stats가 있고 그 값이 있는 경기만 센다(항목마다 matches)</li>
 * <li>값: 합계 항목은 value = 시즌 합, perMatch = 합 ÷ matches. possession은 경기 점유율 평균, passAccuracy는 100 × Σ성공 패스 ÷
 * Σ전체 패스(원본 Passes %는 쓰지 않는다). 두 비율 항목은 value = perMatch</li>
 * <li>반올림 HALF_UP: perMatch·leagueAvg·xG 합은 소수 둘째 자리, 비율 항목은 첫째 자리, 개수 합은 정수</li>
 * <li>순위·평균: 팀마다 보이는 값(반올림한 perMatch)으로. 공동 순위(1, 1, 3), lowerIsBetter 항목은 작을수록 위. leagueAvg는 그 값들의
 * 단순 평균을 다시 반올림. matches가 0인 팀은 value·perMatch·rank가 null이고 순위·평균에서 빠진다</li>
 * <li>팀 평점: (경기, 팀)마다 평점 평균 → 그 평균들의 평균(소수 둘째 자리). 순위·평균은 위와 같다. team_id로 세므로 선수 짝이 없는 선수
 * 평점도 들어간다</li>
 * <li>top: 지금 스쿼드(u·n 제외) 중 짝이 있고 평점 경기가 TOP_MIN_RATED 이상인 선수를 선수 페이지 averageRating과 같은 계산으로.
 * 평점 높은 순 → 평점 경기 많은 순 → webName → id</li>
 * </ul>
 */
@Service
public class SeasonStatsService {

	static final int RECENT_LIMIT = 5;

	static final int TOP_LIMIT = 3;

	/** top에 들어가는 최소 평점 경기 수 */
	static final int TOP_MIN_RATED = 5;

	private static final BigDecimal HUNDRED = BigDecimal.valueOf(100);

	private final SeasonStatsQuery query;

	private final TeamDirectory teams;

	SeasonStatsService(SeasonStatsQuery query, TeamDirectory teams) {
		this.query = query;
		this.teams = teams;
	}

	/** 없는 팀이면 빈 값 */
	public Optional<SeasonStats> forTeam(int teamId, short season) {
		Map<Integer, TeamSummary> teamById = teams.byId();
		TeamSummary team = teamById.get(teamId);
		if (team == null) {
			return Optional.empty();
		}
		List<Game> games = query.games(season);
		Map<Integer, List<TeamGame>> byTeam = sides(games);
		List<TeamGame> own = byTeam.getOrDefault(teamId, List.of());
		Split all = split(own);
		Instant asOf = games.stream().map(Game::kickoffAt).max(Comparator.naturalOrder()).orElse(null);
		return Optional.of(new SeasonStats(team, asOf,
				new SeasonRecord(all.played(), all.won(), all.draw(), all.lost(), all.points()), metrics(byTeam, teamId),
				split(own.stream().filter(TeamGame::home).toList()),
				split(own.stream().filter((g) -> !g.home()).toList()), recent(own, teamById),
				rating(teamId, season, team)));
	}

	/** 경기마다 두 팀 쪽 줄 (통계는 한 번만 해석한다) */
	private static Map<Integer, List<TeamGame>> sides(List<Game> games) {
		Map<Integer, List<TeamGame>> byTeam = new HashMap<>();
		for (Game g : games) {
			MatchStatValues home = MatchStatValues.parse(g.homeStats());
			MatchStatValues away = MatchStatValues.parse(g.awayStats());
			byTeam.computeIfAbsent(g.homeTeamId(), (k) -> new ArrayList<>())
				.add(new TeamGame(g.matchId(), g.kickoffAt(), g.awayTeamId(), true, g.homeScore(), g.awayScore(), home,
						away));
			byTeam.computeIfAbsent(g.awayTeamId(), (k) -> new ArrayList<>())
				.add(new TeamGame(g.matchId(), g.kickoffAt(), g.homeTeamId(), false, g.awayScore(), g.homeScore(), away,
						home));
		}
		return byTeam;
	}

	private static Split split(List<TeamGame> games) {
		int won = 0;
		int draw = 0;
		int lost = 0;
		int goalsFor = 0;
		int goalsAgainst = 0;
		int xgMatches = 0;
		BigDecimal xg = BigDecimal.ZERO;
		for (TeamGame g : games) {
			if (g.goalsFor() > g.goalsAgainst()) {
				won++;
			}
			else if (g.goalsFor() == g.goalsAgainst()) {
				draw++;
			}
			else {
				lost++;
			}
			goalsFor += g.goalsFor();
			goalsAgainst += g.goalsAgainst();
			BigDecimal matchXg = (g.own() != null) ? g.own().xg() : null;
			if (matchXg != null) {
				xg = xg.add(matchXg);
				xgMatches++;
			}
		}
		return new Split(games.size(), won, draw, lost, 3 * won + draw, goalsFor, goalsAgainst,
				(xgMatches > 0) ? xg.setScale(2, RoundingMode.HALF_UP) : null, xgMatches);
	}

	private static Metrics metrics(Map<Integer, List<TeamGame>> byTeam, int teamId) {
		Map<Def, Metric> out = new EnumMap<>(Def.class);
		for (Def def : Def.values()) {
			Map<Integer, Sum> sums = new HashMap<>();
			byTeam.forEach((team, games) -> sums.put(team, Sum.of(games, def.sample)));
			Map<Integer, BigDecimal> shown = new HashMap<>();
			sums.forEach((team, sum) -> shown.put(team, def.kind.perMatch(sum)));
			Sum mine = sums.getOrDefault(teamId, Sum.of(List.of(), def.sample));
			BigDecimal perMatch = shown.get(teamId);
			out.put(def,
					new Metric(def.kind.value(mine), perMatch, average(shown.values(), def.kind.perMatchScale),
							rank(perMatch, shown.values(), def.lowerIsBetter), def.lowerIsBetter, mine.matches));
		}
		return new Metrics(out.get(Def.GOALS_FOR), out.get(Def.GOALS_AGAINST), out.get(Def.XG), out.get(Def.XGA),
				out.get(Def.SHOTS), out.get(Def.SHOTS_ON_TARGET), out.get(Def.SHOTS_AGAINST), out.get(Def.POSSESSION),
				out.get(Def.PASS_ACCURACY), out.get(Def.CORNERS), out.get(Def.FOULS), out.get(Def.YELLOW_CARDS),
				out.get(Def.RED_CARDS), out.get(Def.CLEAN_SHEETS));
	}

	private static List<RecentMatch> recent(List<TeamGame> games, Map<Integer, TeamSummary> teamById) {
		return games.stream()
			.sorted(Comparator.comparing(TeamGame::kickoffAt).thenComparing(TeamGame::matchId).reversed())
			.limit(RECENT_LIMIT)
			.map((g) -> new RecentMatch(g.matchId(), teamById.get(g.opponentId()), g.home() ? "HOME" : "AWAY",
					g.goalsFor(), g.goalsAgainst(), result(g), g.kickoffAt()))
			.toList();
	}

	private static String result(TeamGame g) {
		return (g.goalsFor() > g.goalsAgainst()) ? "W" : (g.goalsFor() == g.goalsAgainst()) ? "D" : "L";
	}

	private TeamRating rating(int teamId, short season, TeamSummary team) {
		Map<Integer, List<BigDecimal>> byTeam = new HashMap<>();
		for (MatchRating r : query.matchRatings(season)) {
			byTeam.computeIfAbsent(r.teamId(), (k) -> new ArrayList<>()).add(r.average());
		}
		Map<Integer, BigDecimal> shown = new HashMap<>();
		byTeam.forEach((t, averages) -> shown.put(t, averages.stream()
			.reduce(BigDecimal.ZERO, BigDecimal::add)
			.divide(BigDecimal.valueOf(averages.size()), 2, RoundingMode.HALF_UP)));
		BigDecimal value = shown.get(teamId);
		return new TeamRating(value, byTeam.getOrDefault(teamId, List.of()).size(), average(shown.values(), 2),
				rank(value, shown.values(), false), top(teamId, season, team));
	}

	private List<TopRated> top(int teamId, short season, TeamSummary team) {
		Map<Integer, List<PlayerRating>> byPlayer = new LinkedHashMap<>();
		for (PlayerRating r : query.playerRatings(teamId, season)) {
			byPlayer.computeIfAbsent(r.playerId(), (k) -> new ArrayList<>()).add(r);
		}
		List<TopRated> candidates = new ArrayList<>();
		byPlayer.forEach((playerId, rows) -> {
			List<BigDecimal> ratings = rows.stream().map(PlayerRating::rating).toList();
			int rated = (int) ratings.stream().filter(Objects::nonNull).count();
			if (rated >= TOP_MIN_RATED) {
				PlayerRating p = rows.get(0);
				candidates.add(new TopRated(new RatedPlayer(playerId, p.webName(), p.nameKo(), p.position(), team,
						PlayerPhoto.url(p.apifootballId())), RatingQuery.average(ratings), rated));
			}
		});
		return candidates.stream()
			.sorted(Comparator.comparing(TopRated::rating, Comparator.reverseOrder())
				.thenComparing(TopRated::ratedMatches, Comparator.reverseOrder())
				.thenComparing((t) -> t.player().webName(), Comparator.nullsLast(Comparator.naturalOrder()))
				.thenComparing((t) -> t.player().id()))
			.limit(TOP_LIMIT)
			.toList();
	}

	/** 보이는 값의 공동 순위(1, 1, 3). 값이 null이면 null, null인 팀은 세지 않는다 */
	static Integer rank(BigDecimal value, Collection<BigDecimal> all, boolean lowerIsBetter) {
		if (value == null) {
			return null;
		}
		int better = 0;
		for (BigDecimal other : all) {
			if (other != null) {
				int c = other.compareTo(value);
				if (lowerIsBetter ? c < 0 : c > 0) {
					better++;
				}
			}
		}
		return better + 1;
	}

	/** null이 아닌 값의 단순 평균 (HALF_UP). 하나도 없으면 null */
	static BigDecimal average(Collection<BigDecimal> all, int scale) {
		List<BigDecimal> values = all.stream().filter(Objects::nonNull).toList();
		if (values.isEmpty()) {
			return null;
		}
		return values.stream()
			.reduce(BigDecimal.ZERO, BigDecimal::add)
			.divide(BigDecimal.valueOf(values.size()), scale, RoundingMode.HALF_UP);
	}

	private static Sample one(int value) {
		return new Sample(BigDecimal.valueOf(value), BigDecimal.ONE);
	}

	private static Sample own(TeamGame g, Function<MatchStatValues, BigDecimal> field) {
		return stat(g.own(), field);
	}

	private static Sample opp(TeamGame g, Function<MatchStatValues, BigDecimal> field) {
		return stat(g.opp(), field);
	}

	private static Sample stat(MatchStatValues side, Function<MatchStatValues, BigDecimal> field) {
		BigDecimal value = (side != null) ? field.apply(side) : null;
		return (value != null) ? new Sample(value, BigDecimal.ONE) : null;
	}

	private static Sample passes(TeamGame g) {
		MatchStatValues side = g.own();
		if (side == null || side.accuratePasses() == null || side.totalPasses() == null
				|| side.totalPasses().signum() <= 0) {
			return null;
		}
		return new Sample(side.accuratePasses(), side.totalPasses());
	}

	/** 한 팀의 한 경기. own·opp는 그 팀·상대 통계(통계 행이 없으면 null) */
	private record TeamGame(int matchId, Instant kickoffAt, int opponentId, boolean home, int goalsFor,
			int goalsAgainst, MatchStatValues own, MatchStatValues opp) {

	}

	/** 한 경기의 (분자, 분모). 값이 없으면 Sample 대신 null */
	private record Sample(BigDecimal num, BigDecimal den) {

	}

	/** 한 팀 한 항목의 시즌 합 */
	private record Sum(BigDecimal num, BigDecimal den, int matches) {

		static Sum of(List<TeamGame> games, Function<TeamGame, Sample> sample) {
			BigDecimal num = BigDecimal.ZERO;
			BigDecimal den = BigDecimal.ZERO;
			int matches = 0;
			for (TeamGame g : games) {
				Sample s = sample.apply(g);
				if (s != null) {
					num = num.add(s.num());
					den = den.add(s.den());
					matches++;
				}
			}
			return new Sum(num, den, matches);
		}

	}

	private enum Kind {

		/** 개수 합(정수), 경기당 소수 둘째 자리 */
		COUNT(0, 2),
		/** xG 합(소수 둘째 자리), 경기당 소수 둘째 자리 */
		DECIMAL(2, 2),
		/** 경기 값의 평균 %, 소수 첫째 자리 */
		MEAN_PERCENT(1, 1),
		/** 100 × Σ분자 ÷ Σ분모, 소수 첫째 자리 */
		RATIO_PERCENT(1, 1);

		final int valueScale;

		final int perMatchScale;

		Kind(int valueScale, int perMatchScale) {
			this.valueScale = valueScale;
			this.perMatchScale = perMatchScale;
		}

		BigDecimal perMatch(Sum s) {
			if (s.matches() == 0) {
				return null;
			}
			if (this == RATIO_PERCENT) {
				return s.num().multiply(HUNDRED).divide(s.den(), perMatchScale, RoundingMode.HALF_UP);
			}
			return s.num().divide(BigDecimal.valueOf(s.matches()), perMatchScale, RoundingMode.HALF_UP);
		}

		BigDecimal value(Sum s) {
			if (s.matches() == 0) {
				return null;
			}
			return (this == COUNT || this == DECIMAL) ? s.num().setScale(valueScale, RoundingMode.HALF_UP)
					: perMatch(s);
		}

	}

	private enum Def {

		GOALS_FOR(false, Kind.COUNT, (g) -> one(g.goalsFor())),
		GOALS_AGAINST(true, Kind.COUNT, (g) -> one(g.goalsAgainst())),
		XG(false, Kind.DECIMAL, (g) -> own(g, MatchStatValues::xg)),
		XGA(true, Kind.DECIMAL, (g) -> opp(g, MatchStatValues::xg)),
		SHOTS(false, Kind.COUNT, (g) -> own(g, MatchStatValues::shots)),
		SHOTS_ON_TARGET(false, Kind.COUNT, (g) -> own(g, MatchStatValues::shotsOnTarget)),
		SHOTS_AGAINST(true, Kind.COUNT, (g) -> opp(g, MatchStatValues::shots)),
		POSSESSION(false, Kind.MEAN_PERCENT, (g) -> own(g, MatchStatValues::possession)),
		PASS_ACCURACY(false, Kind.RATIO_PERCENT, SeasonStatsService::passes),
		CORNERS(false, Kind.COUNT, (g) -> own(g, MatchStatValues::corners)),
		FOULS(true, Kind.COUNT, (g) -> own(g, MatchStatValues::fouls)),
		YELLOW_CARDS(true, Kind.COUNT, (g) -> own(g, MatchStatValues::yellowCards)),
		RED_CARDS(true, Kind.COUNT, (g) -> own(g, MatchStatValues::redCards)),
		CLEAN_SHEETS(false, Kind.COUNT, (g) -> one((g.goalsAgainst() == 0) ? 1 : 0));

		final boolean lowerIsBetter;

		final Kind kind;

		final Function<TeamGame, Sample> sample;

		Def(boolean lowerIsBetter, Kind kind, Function<TeamGame, Sample> sample) {
			this.lowerIsBetter = lowerIsBetter;
			this.kind = kind;
			this.sample = sample;
		}

	}

}
