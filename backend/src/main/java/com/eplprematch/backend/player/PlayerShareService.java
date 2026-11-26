package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.player.PlayerMatchStatRepository.ShareRow;

/**
 * 팀 공격·수비 기여 비중 attShare·dfnShare (5단계, keyPlayers·선수 페이지·부상·결장 목록 공통).
 *
 * <p>
 * 🔸 잠정 정의(후보 ②, 팀원 답이 오면 이 클래스만 바꾼다): 이번 시즌 그 팀 소속(player_match_stats.team_id) 경기 기록만 쓴다.
 * <ul>
 * <li>attShare = 선수 Σ(xg + xa) ÷ 그 팀 경기 전체 Σ(xg + xa)</li>
 * <li>dfnShare = GKP·DEF 선수(지금 FPL 포지션)의 출전 시간 ÷ 그 팀 경기의 GKP·DEF 출전 시간 합. 다른 포지션은 0</li>
 * </ul>
 * 분모가 0이면(시즌 초 등) 비중은 null, 분모가 0보다 큰데 그 팀 기록이 없는 선수는 0. 반올림하지 않은 실수다. 쿼리는 팀마다 1번.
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
		List<ShareRow> rows = stats.findShareTotals(teamId, (short) app.season());
		BigDecimal attTotal = BigDecimal.ZERO;
		long dfnTotal = 0;
		for (ShareRow row : rows) {
			attTotal = attTotal.add(attack(row));
			if (DEFENSIVE.contains(row.position())) {
				dfnTotal += row.minutes();
			}
		}
		Map<Integer, Share> byPlayer = new HashMap<>();
		for (ShareRow row : rows) {
			Double att = (attTotal.signum() > 0) ? attack(row).doubleValue() / attTotal.doubleValue() : null;
			Double dfn = (dfnTotal > 0) ? (DEFENSIVE.contains(row.position()) ? (double) row.minutes() / dfnTotal : 0.0)
					: null;
			byPlayer.put(row.playerId(), new Share(zeroIfNull(row.xg()), zeroIfNull(row.xa()), row.minutes(), att, dfn));
		}
		return new TeamShares(byPlayer, attTotal.signum() > 0, dfnTotal > 0);
	}

	private static BigDecimal attack(ShareRow row) {
		return zeroIfNull(row.xg()).add(zeroIfNull(row.xa()));
	}

	private static BigDecimal zeroIfNull(BigDecimal value) {
		return (value != null) ? value : BigDecimal.ZERO;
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
