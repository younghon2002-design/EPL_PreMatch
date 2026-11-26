package com.eplprematch.backend.team;

import java.math.BigDecimal;
import java.util.Comparator;
import java.util.List;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.player.Player;
import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.player.PlayerShareService.Share;
import com.eplprematch.backend.player.PlayerShareService.TeamShares;
import com.eplprematch.backend.player.PlayerStatus;
import com.eplprematch.backend.team.TeamDetail.KeyPlayer;

/**
 * 팀 상세의 핵심 선수 keyPlayers (5단계, frontend/API_PROPOSAL.md 2절).
 * <ol>
 * <li>후보는 지금 그 팀 소속이고 status가 u·n이 아닌 GKP 밖의 선수(결장 i·s·d는 넣는다: 프론트 '결장 반영' 배너가 쓴다)</li>
 * <li>attShare(없으면 맨 뒤) → 그 팀 소속 xg + xa → 그 팀 소속 출전 시간(모두 많은 순) → webName → id</li>
 * <li>앞에서 KEY_PLAYER_LIMIT명</li>
 * </ol>
 * 비중의 정의는 PlayerShareService(🔸 잠정). xg·xa는 비중과 같은 출처(그 팀 소속 경기 합)이고, 그 팀 기록이 없으면 null.
 */
@Service
public class KeyPlayerCalculator {

	static final int KEY_PLAYER_LIMIT = 5;

	private static final Comparator<Ranked> ORDER = Comparator
		.comparing((Ranked r) -> r.share().attShare(), Comparator.nullsLast(Comparator.reverseOrder()))
		.thenComparing(Ranked::attack, Comparator.reverseOrder())
		.thenComparing((Ranked r) -> r.share().minutes(), Comparator.reverseOrder())
		.thenComparing((Ranked r) -> r.player().getWebName())
		.thenComparing((Ranked r) -> r.player().getPlayerId());

	/** roster: 지금 그 팀 소속 선수 전체 (상태 무관) */
	public List<KeyPlayer> select(List<Player> roster, TeamShares shares) {
		return roster.stream()
			.filter(PlayerStatus::inSquad)
			.filter((p) -> !"GKP".equals(p.getPosition()))
			.map((p) -> new Ranked(p, shares.of(p.getPlayerId())))
			.sorted(ORDER)
			.limit(KEY_PLAYER_LIMIT)
			.map(KeyPlayerCalculator::view)
			.toList();
	}

	private static KeyPlayer view(Ranked r) {
		Player p = r.player();
		Share s = r.share();
		return new KeyPlayer(p.getPlayerId(), p.getWebName(), p.getPosition(), p.getStatus(),
				p.getChanceOfPlayingNext(), s.xg(), s.xa(), s.attShare(), s.dfnShare(), PlayerPhoto.url(p));
	}

	private record Ranked(Player player, Share share) {

		BigDecimal attack() {
			BigDecimal xg = (share.xg() != null) ? share.xg() : BigDecimal.ZERO;
			BigDecimal xa = (share.xa() != null) ? share.xa() : BigDecimal.ZERO;
			return xg.add(xa);
		}

	}

}
