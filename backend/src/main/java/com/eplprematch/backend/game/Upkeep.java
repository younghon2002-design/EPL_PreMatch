package com.eplprematch.backend.game;

import java.time.Clock;
import java.time.Instant;
import java.util.function.BiFunction;
import java.util.function.Function;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * 요청 앞에 하는 정리 (C1이 모든 요청 앞에서 부르던 settle()). 내 끝난 경기 예측 정산(SettlementService)과 주간 기본 지급.
 * <ul>
 * <li>포인트를 바꾸는 쓰기(예측·시즌 예측·구매·장착·출석)는 withAccount 하나로 한다: 트랜잭션 → 프로필 잠금 → 내 정산·주간 지급 →
 * 그 쓰기 → 잔액 저장(save). '정산된 뒤 잔액'으로 판단하고, 정산만 하고 save를 빠뜨리는 길이 없다(GameTx에 두면 Upkeep·
 * SettlementService가 GameTx를 쓰므로 서로를 부르게 되어 여기에 둔다)</li>
 * <li>내 것을 읽는 요청(프로필·지갑·내 기록): beforeOwnRead. 할 일이 있을 때만 잠근다. 실패해도 읽기 응답은 그대로(로그만)</li>
 * <li>주간 기본 지급: 잔액이 REFILL_BELOW(50P)보다 적고 대기 중인 경기 예측이 없으면, 그 KST 주(월요일 시작)의 첫 요청 때
 * +300P(ref_key refill:월요일, 한 번만). 월요일 0시 예약이 아니라 요청 때 계산한다(서버 여러 대여도 예약 작업이 없다). 시즌 예측
 * 대기는 조건에서 뺀다(C1과 같다. 넣으면 시즌 내내 못 받는다)</li>
 * </ul>
 */
@Component
class Upkeep {

	static final int WEEKLY_REFILL = 300;

	/** 주간 기본 지급 기준: 잔액이 이보다 적으면 (C1 규칙 50P, 11-27 승인. 최소 참여 포인트와는 따로 정한다) */
	static final int REFILL_BELOW = 50;

	private static final Logger log = LoggerFactory.getLogger(Upkeep.class);

	private final JdbcTemplate jdbc;

	private final GameTx tx;

	private final Clock clock;

	private final SettlementService settlement;

	Upkeep(JdbcTemplate jdbc, GameTx tx, Clock gameClock, SettlementService settlement) {
		this.jdbc = jdbc;
		this.tx = tx;
		this.clock = gameClock;
		this.settlement = settlement;
	}

	/**
	 * 포인트를 바꾸는 쓰기 한 번: 트랜잭션 → 프로필 잠금 → 내 정산·주간 지급 → work → 잔액 저장. work가 예외를 던지면 정산까지
	 * 모두 되돌린다(롤백). work가 그냥 돌아오면(바뀐 것이 없어도) 늘 save한다
	 */
	<T> T withAccount(long profileId, Function<Account, T> work) {
		return withAccount(profileId, (account) -> null, (account, ignored) -> work.apply(account));
	}

	/**
	 * withAccount와 같고, 잠근 직후 upkeep 전에 beforeUpkeep으로 읽은 것을 work에 넘긴다(예측 저장의 '같은 항목' 판정: upkeep이 방금
	 * 무효로 한 예측도 화면이 보낸 그대로면 통과시키려고)
	 */
	<B, T> T withAccount(long profileId, Function<Account, B> beforeUpkeep, BiFunction<Account, B, T> work) {
		return tx.run(() -> {
			// account.now는 잠금을 얻은 뒤의 시각(리뷰 ⑦)
			Account account = Account.lock(jdbc, profileId, clock);
			B before = beforeUpkeep.apply(account);
			locked(account);
			T result = work.apply(account, before);
			account.save();
			return result;
		});
	}

	/** withAccount 안에서만: 이미 잠근 프로필에 내 정산 → 주간 지급 (정산된 뒤 잔액으로 판단). 밖에서 부르면 save를 빠뜨릴 수 있다 */
	private void locked(Account account) {
		settlement.settleOwn(account);
		refill(account);
	}

	/** 내 것을 읽기 전에. 할 일이 없으면 잠그지 않는다 */
	void beforeOwnRead(GameUser user) {
		Instant now = clock.instant();
		try {
			if (settlement.ownDue(user.profileId()) || refillDue(user.profileId(), now)) {
				withAccount(user.profileId(), (account) -> null);
			}
		}
		catch (RuntimeException ex) {
			log.warn("game upkeep before a read failed (the read goes on): {}", ex.toString());
		}
	}

	/** 랭킹이 나오는 읽기(/api/game, /api/game/leaderboard) 앞: 끝난 경기의 전체 정산(상한 안에서, SettlementService) */
	void beforeBoardRead() {
		settlement.sweep();
	}

	private void refill(Account account) {
		if (account.balance < REFILL_BELOW && !hasPendingMatchPick(account.id)) {
			account.add("refill", "주간 기본 지급 (0P 회복)", WEEKLY_REFILL, refillKey(account.now));
		}
	}

	private boolean refillDue(long profileId, Instant now) {
		return Boolean.TRUE.equals(jdbc.queryForObject("""
				SELECT p.balance < ?
				       AND NOT EXISTS (SELECT 1 FROM game_picks k WHERE k.profile_id = p.profile_id AND k.status = 'pending'
				                       AND k.combo_id IS NULL)
				       AND NOT EXISTS (SELECT 1 FROM game_combos c WHERE c.profile_id = p.profile_id AND c.status = 'pending')
				       AND NOT EXISTS (SELECT 1 FROM game_ledger l WHERE l.profile_id = p.profile_id AND l.ref_key = ?)
				FROM game_profiles p WHERE p.profile_id = ?
				""", Boolean.class, REFILL_BELOW, refillKey(now), profileId));
	}

	private boolean hasPendingMatchPick(long profileId) {
		return Boolean.TRUE.equals(jdbc.queryForObject(
				"SELECT EXISTS (SELECT 1 FROM game_picks WHERE profile_id = ? AND status = 'pending' AND combo_id IS NULL) "
						+ "OR EXISTS (SELECT 1 FROM game_combos WHERE profile_id = ? AND status = 'pending')",
				Boolean.class, profileId, profileId));
	}

	static String refillKey(Instant now) {
		return "refill:" + KstCalendar.weekMonday(now);
	}

}
