package com.eplprematch.backend.game;

import org.springframework.stereotype.Component;

/**
 * 읽기 요청 앞에 하는 일 (C1의 settle()처럼). 내 것을 읽는 요청(프로필·지갑·내 기록)은 내 것만, 랭킹이 나오는 요청은 전체를.
 * 여기서 생긴 실패는 읽기 응답을 막지 않는다(로그만).
 */
@Component
class GameReads {

	/** GET /api/profile·/api/me/wallet·/api/game/me 앞 */
	void beforeOwnRead(GameUser user) {
	}

	/** GET /api/game·/api/game/leaderboard 앞 */
	void beforeBoardRead() {
	}

}
