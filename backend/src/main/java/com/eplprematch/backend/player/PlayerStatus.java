package com.eplprematch.backend.player;

import java.util.Set;

/**
 * FPL 선수 상태 코드 묶음. a 가능, d 불투명, i 부상, s 징계, u 출전 불가(이적·임대 등), n 미등록.
 */
public final class PlayerStatus {

	/** 부상·결장 목록에 넣는 상태 (표시 문구는 프론트가 정한다) */
	public static final Set<String> UNAVAILABLE = Set.of("i", "s", "d");

	/** 스쿼드와 주요 선발 후보에서 빼는 상태 */
	public static final Set<String> NOT_IN_SQUAD = Set.of("u", "n");

	private PlayerStatus() {
	}

	public static boolean inSquad(Player player) {
		return !NOT_IN_SQUAD.contains(player.getStatus());
	}

	public static boolean unavailable(Player player) {
		return UNAVAILABLE.contains(player.getStatus());
	}

}
