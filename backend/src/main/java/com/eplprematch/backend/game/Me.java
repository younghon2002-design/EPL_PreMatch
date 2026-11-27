package com.eplprematch.backend.game;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.Map;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 프로필 me (C1 publicMe와 같은 모양). storage는 'server'(프론트는 'browser'가 아니면 서버 문구를 보인다), admin은 늘 false
 * (관리자는 이번 범위 밖). equipped는 분류 → 아이템(없으면 null).
 */
record Me(String nickname, boolean admin, Integer teamId, TeamSummary team, Instant createdAt, String storage,
		Map<String, ShopCatalog.ShopItem> equipped, Stats stats) {

	static final String STORAGE = "server";

	/** picks: 경기 예측 수(대기 포함), hits: 적중, settled: 정산된 수, bestMultiplier: 적중한 것 중 가장 큰 배수(없으면 null), profit: 순이익 */
	record Stats(int picks, int hits, int settled, BigDecimal bestMultiplier, int profit) {
	}

	/** 프로필을 만들 때만: me + 복구 코드(한 번만 보인다). 토큰은 쿠키로만 간다 */
	record WithRecoveryCode(String nickname, boolean admin, Integer teamId, TeamSummary team, Instant createdAt,
			String storage, Map<String, ShopCatalog.ShopItem> equipped, Stats stats, String recoveryCode) {

		static WithRecoveryCode of(Me me, String recoveryCode) {
			return new WithRecoveryCode(me.nickname(), me.admin(), me.teamId(), me.team(), me.createdAt(), me.storage(),
					me.equipped(), me.stats(), recoveryCode);
		}

	}

}
