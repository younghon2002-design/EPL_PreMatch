package com.eplprematch.backend.team;

import java.time.Instant;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.lineup.UsualPosition;
import com.eplprematch.backend.lineup.UsualPosition.Spot;
import com.eplprematch.backend.player.Player;
import com.eplprematch.backend.player.PlayerMatchStatRepository;
import com.eplprematch.backend.player.PlayerMatchStatRepository.SeasonTotal;
import com.eplprematch.backend.player.PlayerMatchStatRepository.StartedRow;
import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.player.PlayerStatus;
import com.eplprematch.backend.team.StartingXi.Lines;
import com.eplprematch.backend.team.StartingXi.Slot;

/**
 * 시즌 주요 선발 (11-05 실험으로 확정한 규칙).
 * <ol>
 * <li>현재 시즌 경기마다 그 팀 선발 선수의 FPL 포지션 수를 센다. 11명이고 GKP가 1명인 경기만 유효</li>
 * <li>가장 많이 나온 줄 구성(DEF-MID-FWD)을 고른다. 횟수가 같으면 가장 최근 경기에 나온 것</li>
 * <li>후보는 지금 그 팀 소속이고 status가 u·n이 아닌 선수. 선발 수 → 출전 시간(둘 다 많은 순) → webName</li>
 * <li>GKP 1명, DEF·MID·FWD는 줄 구성 수만큼 후보 상위에서 채운다. 모자라면 있는 만큼만</li>
 * <li>유효 경기가 없으면 4-3-3과 players 시즌 누적 starts·minutes로 같은 방식</li>
 * <li>뽑힌 선수마다 평소 자리(usualX·usualY, 12-11): 이번 시즌 이 팀 실제 라인업 grid 평균({@link UsualPosition}). 선정·줄 구성은
 * 바꾸지 않는다</li>
 * </ol>
 * 쿼리는 팀마다 최대 3번(실제 라인업, 경기별 선발, 선수별 합)이다.
 */
@Service
public class StartingXiCalculator {

	static final String DEFAULT_CONFIG = "4-3-3";

	private static final Comparator<Slot> CANDIDATE_ORDER = Comparator.comparingInt(Slot::starts)
		.reversed()
		.thenComparing(Comparator.comparingInt(Slot::minutes).reversed())
		.thenComparing(Slot::webName);

	private final PlayerMatchStatRepository stats;

	private final TeamActualLineupQuery actualLineups;

	private final AppProperties app;

	StartingXiCalculator(PlayerMatchStatRepository stats, TeamActualLineupQuery actualLineups, AppProperties app) {
		this.stats = stats;
		this.actualLineups = actualLineups;
		this.app = app;
	}

	/** roster: 지금 그 팀 소속 선수 전체 (상태 무관) */
	public StartingXi calculate(Integer teamId, List<Player> roster) {
		short season = (short) app.season();
		Map<String, ConfigCount> configs = countConfigs(stats.findStartedPositions(teamId, season));
		if (configs.isEmpty()) {
			List<Slot> candidates = candidates(roster, (p) -> new int[] { p.getStarts(), p.getMinutes() });
			return new StartingXi("default", null, DEFAULT_CONFIG, 0, 0,
					withUsual(fill(DEFAULT_CONFIG, candidates), roster, actualLineups.forTeam(teamId, season)));
		}
		ConfigCount best = configs.values()
			.stream()
			.max(Comparator.comparingInt(ConfigCount::count).thenComparing(ConfigCount::latestKickoff))
			.orElseThrow();
		int matchCount = configs.values().stream().mapToInt(ConfigCount::count).sum();
		Map<Integer, SeasonTotal> totals = stats.findSeasonTotals(teamId, season)
			.stream()
			.collect(Collectors.toMap(SeasonTotal::playerId, Function.identity()));
		List<Slot> candidates = candidates(roster, (p) -> {
			SeasonTotal t = totals.get(p.getPlayerId());
			return (t != null) ? new int[] { t.starts().intValue(), t.minutes().intValue() } : new int[] { 0, 0 };
		});
		return new StartingXi("fpl-starts", null, best.config(), best.count(), matchCount,
				withUsual(fill(best.config(), candidates), roster, actualLineups.forTeam(teamId, season)));
	}

	// 경기별로 선발 포지션 수를 세어 유효 경기의 줄 구성만 모은다
	private static Map<String, ConfigCount> countConfigs(List<StartedRow> rows) {
		Map<Integer, MatchLine> byMatch = new LinkedHashMap<>();
		for (StartedRow row : rows) {
			byMatch.computeIfAbsent(row.matchId(), (id) -> new MatchLine(row.kickoffAt())).add(row.position());
		}
		Map<String, ConfigCount> configs = new HashMap<>();
		for (MatchLine line : byMatch.values()) {
			if (!line.valid()) {
				continue;
			}
			configs.merge(line.config(), new ConfigCount(line.config(), 1, line.kickoffAt), ConfigCount::plus);
		}
		return configs;
	}

	private static List<Slot> candidates(List<Player> roster, Function<Player, int[]> startsAndMinutes) {
		return roster.stream().filter(PlayerStatus::inSquad).map((p) -> {
			int[] sm = startsAndMinutes.apply(p);
			return new Slot(p.getPlayerId(), p.getWebName(), p.getPosition(), p.getStatus(), sm[0], sm[1], p.getNameKo(),
					PlayerPhoto.url(p), p.getShirtNumber(), null, null);
		}).sorted(CANDIDATE_ORDER).toList();
	}

	private static Lines fill(String config, List<Slot> candidates) {
		String[] n = config.split("-");
		return new Lines(top(candidates, "GKP", 1), top(candidates, "DEF", Integer.parseInt(n[0])),
				top(candidates, "MID", Integer.parseInt(n[1])), top(candidates, "FWD", Integer.parseInt(n[2])));
	}

	private static List<Slot> top(List<Slot> candidates, String position, int count) {
		return candidates.stream().filter((s) -> position.equals(s.position())).limit(count).toList();
	}

	// 뽑힌 선수에 평소 자리를 붙인다. 슬롯 player_id가 없는 자리는 그 선수 apifootball_id로 찾는다(UsualPosition)
	private static Lines withUsual(Lines lines, List<Player> roster, List<List<UsualPosition.Slot>> lineups) {
		Map<Integer, Integer> apifootballIds = new HashMap<>();
		roster.forEach((p) -> apifootballIds.put(p.getPlayerId(), p.getApifootballId()));
		Function<List<Slot>, List<Slot>> place = (list) -> list.stream().map((s) -> {
			Optional<Spot> usual = UsualPosition.usual(lineups, s.id(), apifootballIds.get(s.id()))
				.flatMap(UsualPosition.Usual::forApi);
			return s.withUsual(usual.map(Spot::x).orElse(null), usual.map(Spot::y).orElse(null));
		}).toList();
		return new Lines(place.apply(lines.gkp()), place.apply(lines.def()), place.apply(lines.mid()),
				place.apply(lines.fwd()));
	}

	private static final class MatchLine {

		private final Instant kickoffAt;

		private int gkp;

		private int def;

		private int mid;

		private int fwd;

		private int other;

		MatchLine(Instant kickoffAt) {
			this.kickoffAt = kickoffAt;
		}

		void add(String position) {
			switch ((position != null) ? position : "") {
				case "GKP" -> this.gkp++;
				case "DEF" -> this.def++;
				case "MID" -> this.mid++;
				case "FWD" -> this.fwd++;
				default -> this.other++;
			}
		}

		boolean valid() {
			return this.other == 0 && this.gkp == 1 && this.gkp + this.def + this.mid + this.fwd == 11;
		}

		String config() {
			return this.def + "-" + this.mid + "-" + this.fwd;
		}

	}

	private record ConfigCount(String config, int count, Instant latestKickoff) {

		ConfigCount plus(ConfigCount other) {
			Instant latest = this.latestKickoff.isAfter(other.latestKickoff) ? this.latestKickoff : other.latestKickoff;
			return new ConfigCount(this.config, this.count + other.count, latest);
		}

	}

}
