package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.player.PlayerMatchStatRepository.ShareMatchRow;

/**
 * 팀 공격·수비 기여 비중 attShare·dfnShare와 그 순서 (keyPlayers·선수 페이지 shareRank·부상·결장 목록 공통).
 *
 * <p>
 * 정의(11-26 팀원 확정): 모델 팀 값이 반감기 10경기 EWMA라 비중도 같은 가중으로 센다.
 * <ul>
 * <li>가중치: 그 팀의 이번 시즌 끝난(FINISHED) 리그 경기마다 w = 0.5^(age/10). age는 경기 수로, 킥오프가 가장 늦은 경기가 0
 * (matchday가 아니라 kickoff_at 순, 같으면 match_id). 선수 기록이 없는 끝난 경기도 자리를 차지한다</li>
 * <li>player_match_stats.team_id가 그 팀인 행만 (이적 전 기록은 그 팀 몫)</li>
 * <li>attShare = Σ w·(xg + xa)_선수 ÷ Σ w·(xg + xa)_팀. NULL은 0</li>
 * <li>dfnShare = Σ w·pw·minutes_선수 ÷ Σ w·pw·minutes_팀. pw는 지금 FPL 포지션(players.position)의 DEFENCE_WEIGHT</li>
 * </ul>
 * 둘 다 팀 안 합이 1이고 소수 4자리(HALF_UP)로 내려준다. 분모가 0이면 null, 분모가 있는데 그 팀 기록이 없는 선수는 0.
 * 순서(rank)는 반올림 전 attShare + dfnShare(null은 0) → 가중 출전 시간 Σ w·minutes → webName → id, 모두 큰 순·사전순.
 * xg·xa·minutes는 표시용으로 가중치 없는 시즌 합(그 팀 소속)이다. 쿼리는 팀마다 2번(끝난 경기 목록, 경기별 선수 행).
 */
@Service
public class PlayerShareService {

	/** 반감기 (경기 수). 모델 팀 값의 EWMA와 같다 */
	static final int HALF_LIFE_MATCHES = 10;

	/** dfnShare의 포지션 가중치 pw (팀원 가정값, 11-26). 바꿀 때는 여기 한 곳 */
	static final Map<String, Double> DEFENCE_WEIGHT = Map.of("GKP", 1.0, "DEF", 1.0, "MID", 0.5, "FWD", 0.0);

	/** 비중의 소수 자리 */
	static final int SHARE_SCALE = 4;

	private static final Comparator<Ranked> ORDER = Comparator
		.comparingDouble((Ranked r) -> r.share().score())
		.reversed()
		.thenComparing(Comparator.comparingDouble((Ranked r) -> r.share().weightedMinutes()).reversed())
		.thenComparing((Ranked r) -> r.player().getWebName())
		.thenComparing((Ranked r) -> r.player().getPlayerId());

	private final PlayerMatchStatRepository stats;

	private final AppProperties app;

	PlayerShareService(PlayerMatchStatRepository stats, AppProperties app) {
		this.stats = stats;
		this.app = app;
	}

	public TeamShares forTeam(Integer teamId) {
		short season = (short) app.season();
		return compute(stats.findFinishedMatchIds(teamId, season), stats.findShareRows(teamId, season));
	}

	/**
	 * 그 팀의 스쿼드(status u·n 제외, GK 포함)를 비중 순서로. keyPlayers는 앞 6명, shareRank는 이 순서의 자리다.
	 * @param roster 지금 그 팀 소속 선수 전체 (상태 무관)
	 */
	public static List<Player> rank(List<Player> roster, TeamShares shares) {
		return roster.stream()
			.filter(PlayerStatus::inSquad)
			.map((p) -> new Ranked(p, shares.of(p.getPlayerId())))
			.sorted(ORDER)
			.map(Ranked::player)
			.toList();
	}

	/**
	 * DB 없이 계산한다 (단위 테스트가 직접 부른다).
	 * @param finishedNewestFirst 그 팀의 이번 시즌 끝난 경기 id, 킥오프가 늦은 것부터 (age 0, 1, 2 …)
	 * @param rows 그 팀 소속 경기별 선수 행. 끝난 경기 목록에 없는 경기 행은 쓰지 않는다
	 */
	static TeamShares compute(List<Integer> finishedNewestFirst, List<ShareMatchRow> rows) {
		Map<Integer, Integer> ageOf = new HashMap<>();
		for (int age = 0; age < finishedNewestFirst.size(); age++) {
			ageOf.putIfAbsent(finishedNewestFirst.get(age), age);
		}
		// age·선수 순으로 더한다: 같은 기록의 선수는 같은 순서로 더해져 정확히 같은 실수가 된다(동점 정렬)
		List<ShareMatchRow> used = rows.stream()
			.filter((r) -> ageOf.containsKey(r.matchId()))
			.sorted(Comparator.comparing((ShareMatchRow r) -> ageOf.get(r.matchId()))
				.thenComparing(ShareMatchRow::playerId))
			.toList();
		Map<Integer, Sum> sums = new LinkedHashMap<>();
		double attTotal = 0;
		double dfnTotal = 0;
		for (ShareMatchRow row : used) {
			double w = Math.pow(0.5, ageOf.get(row.matchId()) / (double) HALF_LIFE_MATCHES);
			Sum sum = sums.computeIfAbsent(row.playerId(), (id) -> new Sum());
			double attack = w * (zeroIfNull(row.xg()).doubleValue() + zeroIfNull(row.xa()).doubleValue());
			double minutes = (row.minutes() != null) ? row.minutes() : 0;
			double defence = w * DEFENCE_WEIGHT.getOrDefault(row.position(), 0.0) * minutes;
			sum.add(row, attack, defence, w * minutes);
			attTotal += attack;
			dfnTotal += defence;
		}
		boolean hasAttack = attTotal > 0;
		boolean hasDefence = dfnTotal > 0;
		Map<Integer, Share> byPlayer = new HashMap<>();
		for (Map.Entry<Integer, Sum> entry : sums.entrySet()) {
			Sum sum = entry.getValue();
			Double att = hasAttack ? sum.attack / attTotal : null;
			Double dfn = hasDefence ? sum.defence / dfnTotal : null;
			double score = ((att != null) ? att : 0) + ((dfn != null) ? dfn : 0);
			byPlayer.put(entry.getKey(),
					new Share(sum.xg, sum.xa, sum.minutes, round(att), round(dfn), score, sum.weightedMinutes));
		}
		return new TeamShares(byPlayer, hasAttack, hasDefence);
	}

	static Double round(Double value) {
		return (value != null) ? BigDecimal.valueOf(value).setScale(SHARE_SCALE, RoundingMode.HALF_UP).doubleValue()
				: null;
	}

	private static BigDecimal zeroIfNull(BigDecimal value) {
		return (value != null) ? value : BigDecimal.ZERO;
	}

	/** 한 선수의 가중 합과 표시용 시즌 합 */
	private static final class Sum {

		double attack;

		double defence;

		double weightedMinutes;

		BigDecimal xg = BigDecimal.ZERO;

		BigDecimal xa = BigDecimal.ZERO;

		long minutes;

		void add(ShareMatchRow row, double attack, double defence, double weightedMinutes) {
			this.attack += attack;
			this.defence += defence;
			this.weightedMinutes += weightedMinutes;
			xg = xg.add(zeroIfNull(row.xg()));
			xa = xa.add(zeroIfNull(row.xa()));
			minutes += (row.minutes() != null) ? row.minutes() : 0;
		}

	}

	private record Ranked(Player player, Share share) {

	}

	/**
	 * 한 선수의 비중. xg·xa·minutes는 표시용 그 팀 소속 시즌 합(가중 없음), attShare·dfnShare는 소수 4자리.
	 * score(반올림 전 attShare + dfnShare)와 weightedMinutes(Σ w·minutes)는 순서에만 쓰고 응답에는 내보내지 않는다.
	 */
	public record Share(BigDecimal xg, BigDecimal xa, long minutes, Double attShare, Double dfnShare, double score,
			double weightedMinutes) {

	}

	/** 한 팀의 비중. 기록이 없는 선수도 of()로 분모 규칙에 맞는 값(0 또는 null)을 받는다 */
	public record TeamShares(Map<Integer, Share> byPlayer, boolean hasAttack, boolean hasDefence) {

		public Share of(Integer playerId) {
			Share share = byPlayer.get(playerId);
			if (share != null) {
				return share;
			}
			return new Share(null, null, 0, hasAttack ? 0.0 : null, hasDefence ? 0.0 : null, 0, 0);
		}

		/** 그 팀 기록이 하나도 없다 (분모가 둘 다 0) */
		public boolean empty() {
			return !hasAttack && !hasDefence;
		}

	}

}
