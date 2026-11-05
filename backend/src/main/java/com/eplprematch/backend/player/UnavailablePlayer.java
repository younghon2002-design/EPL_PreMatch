package com.eplprematch.backend.player;

import java.time.Instant;

/**
 * 부상·결장 목록의 선수 한 명 (팀 상세, 경기 상세 공통). status가 i·s·d인 선수만 들어간다.
 */
public record UnavailablePlayer(Integer id, String webName, String position, String status, String news,
		Instant newsAddedAt, Short chanceOfPlayingNext) {

	public static UnavailablePlayer from(Player p) {
		return new UnavailablePlayer(p.getPlayerId(), p.getWebName(), p.getPosition(), p.getStatus(), p.getNews(),
				p.getNewsAddedAt(), p.getChanceOfPlayingNext());
	}

}
