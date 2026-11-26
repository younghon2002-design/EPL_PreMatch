package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.player.PlayerMatchStatRepository.ShareMatchRow;

/**
 * 팀 공격·수비 기여 비중 attShare·dfnShare (5단계, keyPlayers·선수 페이지·부상·결장 목록 공통).
 *
 * <p>
 * 🔸 잠정 정의(후보 ②, 팀원 답이 오면 이 클래스만 바꾼다): 이번 시즌 그 팀 소속(player_match_stats.team_id) 경기 기록만 쓴다.
 * <ul>
 * <li>attShare = 선수 Σ(xg + xa) ÷ 그 팀 경기 전체 Σ(xg + xa)</li>
 * <li>dfnShare = GKP·DEF 선수(지금 FPL 포지션)의 출전 시간 ÷ 그 팀 경기의 GKP·DEF 출전 시간 합. 다른 포지션은 0</li>
 * </ul>
 * 분모가 0이면(시즌 초 등) 비중은 null, 분모가 0보다 큰데 그 팀 기록이 없는 선수는 0. 반올림하지 않은 실수다. 쿼리는 팀마다 1번
 * (경기별 행을 읽어 compute가 합친다).
 */
@Service
public class PlayerShareService {

	static final Set<String> DEFENSIVE = Set.of("GKP", "DEF");

	private final PlayerMatchStatRepository stats;

	private final AppProperties app;

	PlayerShareService(PlayerMatchStatRepository stats, AppProperties app) {
		this.stats = stats;
		this.app = app;
	}

	public TeamShares forTeam(Integer teamId) {
		return compute(stats.findShareRows(teamId, (short) app.season()));
	}

	/** 그 팀 소속 경기별 선수 행 → 선수별 비중 (DB 없이 계산, 단위 테스트가 직접 부른다) */
	static TeamShares compute(List<ShareMatchRow> rows) {
		Map<Integer, Sum> sums = new LinkedHashMap<>();
		for (ShareMatchRow row : rows) {
			sums.computeIfAbsent(row.playerId(), (id) -> new Sum(row.position())).add(row);
		}
		BigDecimal attTotal = BigDecimal.ZERO;
		long dfnTotal = 0;
		for (Sum sum : sums.values()) {
			attTotal = attTotal.add(sum.attack());
			if (DEFENSIVE.contains(sum.position)) {
				dfnTotal += sum.minutes;
			}
		}
		Map<Integer, Share> byPlayer = new HashMap<>();
		for (Map.Entry<Integer, Sum> entry : sums.entrySet()) {
			Sum sum = entry.getValue();
			Double att = (attTotal.signum() > 0) ? sum.attack().doubleValue() / attTotal.doubleValue() : null;
			Double dfn = (dfnTotal > 0) ? (DEFENSIVE.contains(sum.position) ? (double) sum.minutes / dfnTotal : 0.0)
					: null;
			byPlayer.put(entry.getKey(), new Share(sum.xg, sum.xa, sum.minutes, att, dfn));
		}
		return new TeamShares(byPlayer, attTotal.signum() > 0, dfnTotal > 0);
	}

	private static BigDecimal zeroIfNull(BigDecimal value) {
		return (value != null) ? value : BigDecimal.ZERO;
	}

	/** 한 선수의 경기별 행 합 */
	private static final class Sum {

		final String position;

		BigDecimal xg = BigDecimal.ZERO;

		BigDecimal xa = BigDecimal.ZERO;

		long minutes;

		Sum(String position) {
			this.position = position;
		}

		void add(ShareMatchRow row) {
			xg = xg.add(zeroIfNull(row.xg()));
			xa = xa.add(zeroIfNull(row.xa()));
			minutes += (row.minutes() != null) ? row.minutes() : 0;
		}

		BigDecimal attack() {
			return xg.add(xa);
		}

	}

	/** 한 선수의 그 팀 소속 기록 합과 비중. xg·xa는 그 팀 소속 경기 합 */
	public record Share(BigDecimal xg, BigDecimal xa, long minutes, Double attShare, Double dfnShare) {

	}

	/** 한 팀의 비중. 기록이 없는 선수도 of()로 분모 규칙에 맞는 값(0 또는 null)을 받는다 */
	public record TeamShares(Map<Integer, Share> byPlayer, boolean hasAttack, boolean hasDefence) {

		public Share of(Integer playerId) {
			Share share = byPlayer.get(playerId);
			if (share != null) {
				return share;
			}
			return new Share(null, null, 0, hasAttack ? 0.0 : null, hasDefence ? 0.0 : null);
		}

	}

}
