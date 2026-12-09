package com.eplprematch.backend.player;

import java.time.Instant;

/**
 * 부상·결장 목록의 선수 한 명 (팀 상세, 경기 상세 공통). status가 i·s·d인 선수만 들어간다.
 */
public record UnavailablePlayer(Integer id, String webName, String position, String status, String news,
		Instant newsAddedAt, Short chanceOfPlayingNext, Double attShare, Double dfnShare, String nameKo,
		String photoUrl, Short shirtNumber) {

	/**
	 * attShare·dfnShare는 그 선수 지금 소속 팀의 비중 (PlayerShareService, 5단계). nameKo·photoUrl은 12-1 선수 정보.
	 * shirtNumber(12-09, 화면 결장 목록이 사진 대신 쓴다)는 라인업·스쿼드와 같은 players 값 그대로: 없으면 null, 같은 팀에 같은
	 * 번호가 있어도 거르지 않는다
	 */
	public static UnavailablePlayer from(Player p, PlayerShareService.TeamShares shares) {
		PlayerShareService.Share share = shares.of(p.getPlayerId());
		return new UnavailablePlayer(p.getPlayerId(), p.getWebName(), p.getPosition(), p.getStatus(), p.getNews(),
				p.getNewsAddedAt(), p.getChanceOfPlayingNext(), share.attShare(), share.dfnShare(), p.getNameKo(),
				PlayerPhoto.url(p), p.getShirtNumber());
	}

}
