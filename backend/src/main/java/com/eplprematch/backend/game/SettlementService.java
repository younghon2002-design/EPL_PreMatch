package com.eplprematch.backend.game;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import com.eplprematch.backend.match.Outcome;
import com.eplprematch.backend.match.RewardMultiplier;

/**
 * 예측 정산 (C2). 웹 서버 안 예약 작업(@Scheduled)이 아니라 요청 때 한다(서버가 여러 대라 예약 작업은 대수만큼 돈다, 8-b 메모).
 * <p>
 * <b>한 번만 지급</b>은 DB가 보장한다: 프로필 행 잠금 → 예측 행 조건부 갱신(status = 'pending'일 때만, 1행이어야 지급) → 거래 내역
 * 유일 키(settle:예측 id). 서버 몇 대가 같은 예측을 동시에 정산해도 두 번째는 0행으로 끝난다.
 * <ul>
 * <li>FINISHED·AWARDED + 점수 있음: 맞히면 floor(참여 포인트 × 저장된 배수) 지급(win), 틀리면 0(miss, delta 0 한 줄). 순이익 캐시에
 * 지급 − 참여 포인트. AWARDED(몰수 등으로 결과가 정해진 경기)는 점수가 있으면 FINISHED와 같다(리뷰 ⑧)</li>
 * <li>POSTPONED·CANCELLED: 대기 예측은 참여 포인트를 돌려주고(refund, void:예측 id) 예측 행을 지운다(일정이 다시 잡히면 새로 예측).
 * 대기로 두면 주간 기본 지급을 영영 못 받는다</li>
 * <li>그 밖에 킥오프 뒤 VOID_AFTER(14일)가 지나도 대기인 예측(SUSPENDED, 점수 없는 FINISHED, 상태가 갱신되지 않은 경기 등)도 같은 식으로
 * 돌려주고 지운다(리뷰 ⑧: 영영 대기면 주간 기본 지급을 못 받고 참여 포인트가 묶인다). 14일 전에는 그대로 대기</li>
 * <li>한 예측의 정산 키(settle:·void:)가 이미 있으면 예외로 그 프로필의 트랜잭션을 되돌린다. sweep은 그 프로필만 건너뛰고 다음으로
 * 간다</li>
 * <li><b>조합(V21)</b>: 조합에 든 예측(다리)은 경기별로 상태만 정한다(won·lost, 지급 0, 거래 내역 없음). 다리 하나가 틀리면 그 조합은
 * 바로 빗나감(miss, combo:조합 id), 다리가 모두 맞으면 floor(참여 포인트 × 조합 배수) 지급(win). 연기·취소·14일 무효인 다리는 지우고
 * 남은 다리 배수로 조합 배수를 다시 곱한다. 남은 다리가 없으면 참여 포인트를 돌려주고(refund, void-combo:조합 id) 조합을 지운다.
 * 이미 끝난 조합의 남은 다리는 상태만 정한다</li>
 * </ul>
 * 누가 하나:
 * <ul>
 * <li>settleOwn: 그 사람의 쓰기·내 것 읽기에서, 이미 잡은 그 프로필 잠금 안에서 그 사람 것만(많아야 수십 개)</li>
 * <li>sweep: 랭킹이 나오는 읽기(/api/game, /api/game/leaderboard)에서 전체를. 요청 한 번에 끝난 경기 max-matches개, 그 경기에
 * 대기 예측이 있는 프로필 max-profiles명까지 시도하고, 첫 프로필을 시도한 뒤에는 max-time이 지나면 멈춘다(정산한 것이 0개여도:
 * 앞 프로필이 잠겨 있거나 다른 서버가 이미 정산했을 때). 남은 것은 다음 요청이 잇는다. 서버 안에서는 한 번에 하나만
 * (다른 요청이 정산 중이면 기다리지 않고 건너뜀), interval 간격. 프로필은 SKIP LOCKED로 잠가 사용자가 쓰고 있는 프로필은 건너뛴다
 * (그 사람 요청이 직접 정산한다) → 정산이 사용자를 기다리지도, 사용자가 정산을 길게 기다리지도 않는다</li>
 * </ul>
 */
@Service
class SettlementService {

	/** 점수가 있으면 결과대로 정산하는 상태 */
	static final Set<String> SCORED = Set.of("FINISHED", "AWARDED");

	/** 킥오프 뒤 이만큼 지나도 대기인 예측은 무효(반환·삭제) */
	static final Duration VOID_AFTER = Duration.ofDays(14);

	/** 정산할 예측의 경기 조건. 자리표시자 하나: 무효 기준 시각(voidBefore) */
	static final String SETTLEABLE = """
			((m.status IN ('FINISHED', 'AWARDED') AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL)
			 OR m.status IN ('POSTPONED', 'CANCELLED') OR m.kickoff_at < ?)""";

	private static final Logger log = LoggerFactory.getLogger(SettlementService.class);

	private final JdbcTemplate jdbc;

	private final GameTx tx;

	private final Clock clock;

	private final GameProperties.Settle limits;

	private final AtomicBoolean running = new AtomicBoolean();

	private final AtomicLong lastSweepMillis = new AtomicLong(Long.MIN_VALUE / 2);

	SettlementService(JdbcTemplate jdbc, GameTx tx, Clock gameClock, GameProperties props) {
		this.jdbc = jdbc;
		this.tx = tx;
		this.clock = gameClock;
		this.limits = props.settle();
	}

	private record Due(long pickId, String choice, int stake, BigDecimal multiplier, String status, Short homeScore,
			Short awayScore, String label, Long comboId) {
	}

	private record Combo(int stake, BigDecimal multiplier) {
	}

	/** SETTLEABLE의 자리표시자: 이 시각보다 먼저 킥오프한 경기의 대기 예측은 무효 */
	static OffsetDateTime voidBefore(Instant now) {
		return Account.at(now.minus(VOID_AFTER));
	}

	/** 사용자 한 명의 정산할 예측이 있나 (읽기 전에, 잠그지 않고) */
	boolean ownDue(long profileId) {
		return Boolean.TRUE.equals(jdbc.queryForObject("SELECT EXISTS (SELECT 1 FROM game_picks p JOIN matches m ON "
				+ "m.match_id = p.match_id WHERE p.profile_id = ? AND p.status = 'pending' AND " + SETTLEABLE + ")",
				Boolean.class, profileId, voidBefore(clock.instant())));
	}

	/** 잠근 프로필의 정산할 예측을 모두. 정산한 예측 수 */
	int settleOwn(Account account) {
		return settle(account, null);
	}

	/** 잠근 프로필의 정산할 예측 (matchIds가 있으면 그 경기만). 정산한 예측 수 */
	private int settle(Account account, Integer[] matchIds) {
		GameTx.requireTransaction();
		List<Due> due = jdbc.query("""
				SELECT p.pick_id, p.choice, p.stake, p.multiplier, m.status, m.home_score, m.away_score,
				       th.name_ko || ' vs ' || ta.name_ko, p.combo_id
				FROM game_picks p JOIN matches m ON m.match_id = p.match_id
				JOIN teams th ON th.team_id = m.home_team_id JOIN teams ta ON ta.team_id = m.away_team_id
				WHERE p.profile_id = ? AND p.status = 'pending' AND (?::int[] IS NULL OR p.match_id = ANY (?::int[]))
				  AND """ + SETTLEABLE + """
				 ORDER BY m.kickoff_at, p.pick_id
				""", (rs, n) -> new Due(rs.getLong(1), rs.getString(2), rs.getInt(3), rs.getBigDecimal(4), rs.getString(5),
				score(rs, 6), score(rs, 7), rs.getString(8), rs.getObject(9, Long.class)), account.id, matchIds, matchIds, voidBefore(account.now));
		int settled = 0;
		for (Due d : due) {
			settled += settleOne(account, d) ? 1 : 0;
		}
		return settled;
	}

	private static Short score(java.sql.ResultSet rs, int column) throws java.sql.SQLException {
		short value = rs.getShort(column);
		return rs.wasNull() ? null : value;
	}

	private boolean settleOne(Account account, Due d) {
		if (d.comboId() != null) {
			return settleLeg(account, d);
		}
		Instant now = account.now;
		boolean scored = SCORED.contains(d.status()) && d.homeScore() != null && d.awayScore() != null;
		if (!scored) {
			// 연기·취소, 또는 킥오프 14일이 지나도 결과가 없는 경기: 참여 포인트를 돌려주고 예측을 지운다
			if (jdbc.update("DELETE FROM game_picks WHERE pick_id = ? AND status = 'pending'", d.pickId()) != 1) {
				return false;
			}
			String reason = FeaturedRound.SET_ASIDE.contains(d.status()) ? "경기 연기·취소" : "경기 결과 없음(킥오프 14일 지남)";
			if (!account.add("refund", reason + " · " + d.label() + " 참여 포인트 반환", d.stake(), "void:" + d.pickId())) {
				// 환불 키가 이미 있다: 예측만 지우고 환불 없이 커밋하지 않게 되돌린다(정산 두 번과 같은 취급)
				throw new IllegalStateException("voided twice: pick " + d.pickId());
			}
			return true;
		}
		boolean won = Outcome.of(d.homeScore(), d.awayScore()).name().equals(d.choice());
		int payout = won ? RewardMultiplier.payout(d.stake(), d.multiplier()) : 0;
		int rows = jdbc.update("""
				UPDATE game_picks SET status = ?, payout = ?, settled_at = ? WHERE pick_id = ? AND status = 'pending'
				""", won ? "won" : "lost", payout, Account.at(now), d.pickId());
		if (rows != 1) {
			return false;
		}
		String refKey = "settle:" + d.pickId();
		boolean added = won
				? account.add("win", "적중 · " + d.label() + " (" + d.stake() + "P × " + d.multiplier().toPlainString() + ")",
						payout, refKey)
				: account.add("miss", "빗나감 · " + d.label() + " (참여 " + d.stake() + "P)", 0, refKey);
		if (!added) {
			throw new IllegalStateException("settled twice: pick " + d.pickId());
		}
		account.addProfit(payout - d.stake());
		return true;
	}

	/** 조합에 든 예측 하나: 상태만 정하고(무효면 지움) 조합을 다시 본다. 돈은 조합 단위로만 움직인다 */
	private boolean settleLeg(Account account, Due d) {
		boolean scored = SCORED.contains(d.status()) && d.homeScore() != null && d.awayScore() != null;
		if (!scored) {
			if (jdbc.update("DELETE FROM game_picks WHERE pick_id = ? AND status = 'pending'", d.pickId()) != 1) {
				return false;
			}
			reprice(account, d.comboId());
			return true;
		}
		boolean won = Outcome.of(d.homeScore(), d.awayScore()).name().equals(d.choice());
		int rows = jdbc.update("""
				UPDATE game_picks SET status = ?, payout = 0, settled_at = ? WHERE pick_id = ? AND status = 'pending'
				""", won ? "won" : "lost", Account.at(account.now), d.pickId());
		if (rows != 1) {
			return false;
		}
		resolveCombo(account, d.comboId());
		return true;
	}

	/** 대기 중인 조합 (잠근 프로필의 것만). 끝났거나 없으면 null */
	private Combo pendingCombo(Account account, long comboId) {
		return jdbc.query("SELECT stake, multiplier FROM game_combos WHERE combo_id = ? AND profile_id = ? AND status = 'pending'",
				(rs) -> rs.next() ? new Combo(rs.getInt(1), rs.getBigDecimal(2)) : null, comboId, account.id);
	}

	/** 다리가 무효로 빠진 뒤: 남은 다리 배수로 다시 곱하거나, 남은 다리가 없으면 참여 포인트를 돌려주고 조합을 지운다 */
	private void reprice(Account account, long comboId) {
		Combo combo = pendingCombo(account, comboId);
		if (combo == null) {
			return;
		}
		List<BigDecimal> left = jdbc.queryForList("SELECT multiplier FROM game_picks WHERE combo_id = ?", BigDecimal.class,
				comboId);
		if (left.isEmpty()) {
			if (jdbc.update("DELETE FROM game_combos WHERE combo_id = ? AND status = 'pending'", comboId) != 1) {
				return;
			}
			if (!account.add("refund", "조합 경기 모두 무효 · 참여 포인트 반환", combo.stake(), "void-combo:" + comboId)) {
				throw new IllegalStateException("voided twice: combo " + comboId);
			}
			return;
		}
		jdbc.update("UPDATE game_combos SET multiplier = ? WHERE combo_id = ? AND status = 'pending'",
				PickService.comboMultiplier(left), comboId);
		resolveCombo(account, comboId);
	}

	/** 다리 하나라도 틀리면 빗나감, 모두 맞았으면 지급. 아직 대기 다리가 있으면 그대로 */
	private void resolveCombo(Account account, long comboId) {
		Combo combo = pendingCombo(account, comboId);
		if (combo == null) {
			return;
		}
		int[] counts = jdbc.queryForObject("""
				SELECT count(*) FILTER (WHERE status = 'lost'), count(*) FILTER (WHERE status = 'pending'), count(*)
				FROM game_picks WHERE combo_id = ?
				""", (rs, n) -> new int[] { rs.getInt(1), rs.getInt(2), rs.getInt(3) }, comboId);
		boolean lost = counts[0] > 0;
		if (!lost && counts[1] > 0) {
			return;
		}
		int payout = lost ? 0 : RewardMultiplier.payout(combo.stake(), combo.multiplier());
		int rows = jdbc.update("""
				UPDATE game_combos SET status = ?, payout = ?, settled_at = ? WHERE combo_id = ? AND status = 'pending'
				""", lost ? "lost" : "won", payout, Account.at(account.now), comboId);
		if (rows != 1) {
			return;
		}
		String refKey = "combo:" + comboId;
		boolean added = lost
				? account.add("miss", "조합 빗나감 · " + counts[2] + "경기 (참여 " + combo.stake() + "P)", 0, refKey)
				: account.add("win", "조합 적중 · " + counts[2] + "경기 (" + combo.stake() + "P × "
						+ combo.multiplier().toPlainString() + ")", payout, refKey);
		if (!added) {
			throw new IllegalStateException("settled twice: combo " + comboId);
		}
		account.addProfit(payout - combo.stake());
	}

	/** 랭킹이 나오는 읽기 앞: 전체 정산을 상한 안에서. 실패해도 읽기는 그대로 */
	void sweep() {
		long nowMillis = clock.millis();
		if (nowMillis - lastSweepMillis.get() < limits.interval().toMillis() || !running.compareAndSet(false, true)) {
			return;
		}
		try {
			lastSweepMillis.set(nowMillis);
			sweepOnce();
		}
		catch (RuntimeException ex) {
			log.warn("game settlement sweep stopped (the next request goes on): {}", ex.toString());
		}
		finally {
			running.set(false);
		}
	}

	/** 한 번의 전체 정산. 정산한 예측 수 (테스트용). 시도하는 프로필 수는 목록의 LIMIT max-profiles가 막는다 */
	int sweepOnce() {
		long deadline = clock.millis() + limits.maxTime().toMillis();
		List<Integer> matches = jdbc.queryForList("""
				SELECT m.match_id FROM matches m
				WHERE EXISTS (SELECT 1 FROM game_picks p WHERE p.match_id = m.match_id AND p.status = 'pending') AND """
				+ SETTLEABLE + " ORDER BY m.kickoff_at, m.match_id LIMIT ?", Integer.class, voidBefore(clock.instant()),
				limits.maxMatches());
		if (matches.isEmpty()) {
			return 0;
		}
		Integer[] chosen = matches.toArray(new Integer[0]);
		List<Long> profiles = jdbc.queryForList("""
				SELECT DISTINCT profile_id FROM game_picks WHERE status = 'pending' AND match_id = ANY (?::int[])
				ORDER BY profile_id LIMIT ?
				""", Long.class, chosen, limits.maxProfiles());
		int done = 0;
		int attempted = 0;
		for (long profileId : profiles) {
			// 상한은 '시도한 프로필' 기준(리뷰 ④): 정산한 수로 세면 앞 프로필이 모두 0개일 때 시간 상한 없이 목록 끝까지 돈다
			if (attempted > 0 && clock.millis() >= deadline) {
				break;
			}
			attempted++;
			done += sweepProfile(profileId, chosen);
		}
		return done;
	}

	/**
	 * 프로필 하나를 자기 트랜잭션에서. 실패하면 그 프로필만 되돌리고 로그를 남긴 뒤 다음 프로필로 간다(리뷰 ⑤): 목록이 profile_id
	 * 순이라, 예외가 sweep을 끝내면 늘 같은 프로필에서 멈춰 뒤 프로필이 영영 정산되지 않는다
	 */
	private int sweepProfile(long profileId, Integer[] chosen) {
		try {
			return tx.run(() -> {
				Account account = Account.tryLock(jdbc, profileId, clock);
				if (account == null) {
					return 0;
				}
				int n = settle(account, chosen);
				account.save();
				return n;
			});
		}
		catch (RuntimeException ex) {
			log.warn("game settlement of one profile failed (the sweep goes on): {}", ex.toString());
			return 0;
		}
	}

}
