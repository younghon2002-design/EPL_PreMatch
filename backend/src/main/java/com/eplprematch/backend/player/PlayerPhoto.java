package com.eplprematch.backend.player;

/**
 * 선수 얼굴 사진 주소 (API-Football). players.apifootball_id(V6)로 만든다: API-Football 경기 원본의
 * players[].player.photo가 모두 이 형식이다(로컬 원본 3,839행 확인, 5단계). 짝이 없는 선수는 null이고 프론트가 이니셜을 보여 준다.
 */
public final class PlayerPhoto {

	static final String URL_FORMAT = "https://media.api-sports.io/football/players/%d.png";

	private PlayerPhoto() {
	}

	public static String url(Integer apifootballId) {
		return (apifootballId != null) ? URL_FORMAT.formatted(apifootballId) : null;
	}

	public static String url(Player player) {
		return url(player.getApifootballId());
	}

}
