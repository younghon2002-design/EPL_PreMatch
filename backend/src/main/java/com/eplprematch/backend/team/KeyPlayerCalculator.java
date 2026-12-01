package com.eplprematch.backend.team;

import java.util.List;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.player.Player;
import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.player.PlayerShareService;
import com.eplprematch.backend.player.PlayerShareService.Share;
import com.eplprematch.backend.player.PlayerShareService.TeamShares;
import com.eplprematch.backend.team.TeamDetail.KeyPlayer;

/**
 * 팀 상세의 핵심 선수 keyPlayers (11-26 팀원 정의).
 * <ol>
 * <li>후보는 지금 그 팀 소속이고 status가 u·n이 아닌 선수. GK와 결장 i·s·d도 넣는다(프론트 '결장 반영' 배너가 쓴다)</li>
 * <li>PlayerShareService.rank 순서: attShare + dfnShare → 가중 출전 시간 → webName → id</li>
 * <li>앞에서 KEY_PLAYER_LIMIT명. 선수 페이지 shareRank가 1~6이면 정확히 이 목록에 있다</li>
 * </ol>
 * xg·xa는 표시용 그 팀 소속 시즌 합(가중 없음)이고, 그 팀 기록이 없으면 null.
 */
@Service
public class KeyPlayerCalculator {

	static final int KEY_PLAYER_LIMIT = 6;

	/** roster: 지금 그 팀 소속 선수 전체 (상태 무관) */
	public List<KeyPlayer> select(List<Player> roster, TeamShares shares) {
		return PlayerShareService.rank(roster, shares)
			.stream()
			.limit(KEY_PLAYER_LIMIT)
			.map((p) -> view(p, shares.of(p.getPlayerId())))
			.toList();
	}

	private static KeyPlayer view(Player p, Share s) {
		return new KeyPlayer(p.getPlayerId(), p.getWebName(), p.getPosition(), p.getStatus(),
				p.getChanceOfPlayingNext(), s.xg(), s.xa(), s.attShare(), s.dfnShare(), PlayerPhoto.url(p),
				p.getNameKo());
	}

}
