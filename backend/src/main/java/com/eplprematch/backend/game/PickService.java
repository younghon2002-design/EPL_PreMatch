package com.eplprematch.backend.game;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.JsonNode;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.match.Outcome;

/**
 * 예측 저장 (C1 PUT /api/game/picks·/api/game/season-pick과 같은 규칙). 보상 배수는 서버가 저장하는 순간의 표시용 예측 확률로
 * 계산해 예측에 고정한다(브라우저 값은 믿지 않는다).
 * <ul>
 * <li>참여 포인트는 경기·시즌 모두 10~50,000P, 10P 단위(12-09 팀원 화면. 11-30부터 경기 10~500P, 그 전 50·100·300·500, 시즌은
 * 100·300·500·1000이었다). 저장하는 순간 잔액에서 빠진다</li>
 * <li>킥오프 전에 바꾸면 이전 참여 포인트를 돌려준 뒤(refund) 새로 참여한다(pick). 배수도 그때 값으로 다시 고정된다</li>
 * <li>예측할 수 있는 경기: 지금 주요 매치(FeaturedRound)에 있고 SCHEDULED·TIMED이고 킥오프 전. 아니면 409 match N: closed. 상태·킥오프와
 * 시각은 프로필을 잠근 뒤 트랜잭션 안에서 다시 읽은 값이다(잠금을 기다리는 동안 킥오프가 지나거나 연기된 경기는 마감)</li>
 * <li><b>이미 저장된 것과 같은 항목은 상태와 관계없이 그냥 통과한다</b>(마감 검사도 하지 않는다). 지금 화면은 바뀐 예측만
 * 보낸다(11-29, frontend/src/pages/game/GamePage.jsx). 처음 화면은 킥오프가 지난 대기 예측까지 다시 보냈고, 같은 요청의 재시도나 내
 * 예측 전부를 보내는 클라이언트가 이미 시작한 경기 때문에 409가 되지 않게 그대로 둔다(C1 규칙이면 한 경기라도 시작되면 다른 경기
 * 저장이 모두 409가 된다). '저장된 것'은 이 요청의 정산(upkeep) 전 기준이라, 그 정산이 방금 연기·취소로 무효 처리한 예측을 다시
 * 보내도 통과한다</li>
 * <li>검사 순서: 400(본문) → (같은 잠금 안에서 내 정산·주간 지급) → 400(바뀐 항목 수) → 409 마감 → 409 예측 없음 → 409 포인트 부족.
 * 잔액은 '바뀐 항목의 새 참여 포인트 − 그 항목의 이전 참여 포인트'로 판단하고, 환불을 먼저 쓴 뒤 차감한다</li>
 * <li><b>조합(12-19)</b>: 본문에 {@code combo: true}가 있고 2경기 이상이면 하나의 조합으로 저장한다. 모두 새 경기여야 하고(409 combo:
 * only new picks) 참여 포인트가 같아야 한다(400). 참여 포인트는 한 번만 빠지고, 조합 배수는 경기 배수를 곱한 값(둘째 자리 버림,
 * 계산 한도 ×40,000 = 50,000P × 40,000이 int 안). 조합에 든 경기는 바꿀 수 없다(409 match N: in combo). 같은 요청을 다시
 * 보내면 바뀐 항목이 없어 그냥 통과한다. combo가 없으면 예전처럼 경기마다 따로 계산한다</li>
 * </ul>
 */
@Service
class PickService {

	/** 참여 포인트로 받는 값: min~max, step 단위. 검사·400 문구·rules 응답이 모두 이 한 곳을 쓴다 */
	record StakeRule(int min, int max, int step) {

		boolean allows(int stake) {
			return stake >= min && stake <= max && stake % step == 0;
		}

		String message() {
			return "stake must be " + min + "-" + max + " in steps of " + step;
		}

	}

	/** 경기·시즌 예측 참여 포인트 (DB CHECK V20과 같다, 화면 frontend/src/lib/points.js와 같다) */
	static final StakeRule STAKE = new StakeRule(10, 50_000, 10);

	/** 화면의 참여 포인트 처음 값(rules.defaultStake, C1과 같다) */
	static final int DEFAULT_STAKE = 100;

	/**
	 * rules.stakes·rules.seasonStakes: 12-09 전 화면(배포 전에 열어 둔 탭)이 바로 읽는 빠른 선택 목록이라 그대로 보낸다(없으면 그 화면이
	 * 깨진다). 고를 수 있는 값은 STAKE 범위 전부이고 두 목록 값도 그 안이다. 지금 화면은 seasonStakeStep이 있으면 목록을 읽지 않는다
	 */
	static final List<Integer> STAKES = List.of(50, 100, 300, 500);

	static final List<Integer> SEASON_STAKES = List.of(100, 300, 500, 1000);

	static final int MAX_ENTRIES = 50;

	static final int MAX_CHANGES = 10;

	static final Set<String> OPEN = Set.of("SCHEDULED", "TIMED");

	/** 조합 배수 계산 한도 (DB CHECK V21과 같다). 50,000P × 40,000 = 20억P라 지급액이 int를 넘지 않는다 */
	static final BigDecimal MAX_COMBO_MULTIPLIER = new BigDecimal("40000.00");

	/** 경기 배수들을 곱한 조합 배수: 둘째 자리 버림, 한도 MAX_COMBO_MULTIPLIER */
	static BigDecimal comboMultiplier(List<BigDecimal> legs) {
		BigDecimal product = BigDecimal.ONE;
		for (BigDecimal m : legs) {
			product = product.multiply(m);
			if (product.compareTo(MAX_COMBO_MULTIPLIER) >= 0) {
				return MAX_COMBO_MULTIPLIER;
			}
		}
		return product.setScale(2, RoundingMode.DOWN);
	}

	private static final Pattern MATCH_ID = Pattern.compile("[1-9][0-9]{0,9}");

	private final JdbcTemplate jdbc;

	private final Upkeep upkeep;

	private final SeasonOptions seasonOptions;

	private final GameProperties props;

	private final int season;

	PickService(JdbcTemplate jdbc, Upkeep upkeep, SeasonOptions seasonOptions, GameProperties props, AppProperties app) {
		this.jdbc = jdbc;
		this.upkeep = upkeep;
		this.seasonOptions = seasonOptions;
		this.props = props;
		this.season = app.season();
	}

	/**
	 * 내 경기 예측 한 건 (C1 모양: {choice, stake, multiplier, status, at}). 조합에 든 예측이면 combo(조합 id)·comboMultiplier
	 * (조합 배수)·comboStatus가 있고 stake는 조합의 참여 포인트다. 따로 계산하는 예측은 셋 다 null
	 */
	record Pick(String choice, int stake, BigDecimal multiplier, String status, Instant at, Long combo,
			BigDecimal comboMultiplier, String comboStatus) {
	}

	record SeasonPick(int teamId, String name, int stake, BigDecimal multiplier, String status, Instant at) {
	}

	record Saved(int balance, Map<String, Pick> picks) {
	}

	record SeasonSaved(int balance, SeasonPick seasonPick) {
	}

	private record Wanted(int matchId, String choice, int stake) {
	}

	private record Parsed(List<Wanted> wanted, boolean combo) {
	}

	private record Existing(long pickId, String choice, int stake, String status, Long comboId) {
	}

	static String label(MatchSummary m) {
		return m.home().nameKo() + " vs " + m.away().nameKo();
	}

	Saved savePicks(long profileId, JsonNode body, FeaturedRound.Round round) {
		Parsed parsed = parse(body);
		List<Wanted> wanted = parsed.wanted();
		boolean combo = parsed.combo() && wanted.size() >= 2;
		if (combo && wanted.stream().map(Wanted::stake).distinct().count() > 1) {
			throw ProfileService.bad("combo: every pick needs the same stake");
		}
		Map<Integer, MatchSummary> featured = new LinkedHashMap<>();
		round.matches().forEach((m) -> featured.put(m.id(), m));
		return upkeep.withAccount(profileId, (account) -> existing(profileId), (account, before) -> {
			Instant now = account.now;
			// '같은 항목'은 upkeep 전의 예측으로 판정한다(리뷰 ⑥): upkeep이 방금 무효로 한 연기 경기 예측을 화면이 다시 보내도 통과.
			// 환불·마감 판단은 upkeep 뒤의 예측(existing)으로 한다
			Map<Integer, Existing> existing = existing(profileId);
			List<Wanted> changed = new ArrayList<>();
			for (Wanted w : wanted) {
				Existing b = before.get(w.matchId());
				if (b == null || !b.choice().equals(w.choice()) || b.stake() != w.stake()) {
					changed.add(w);
				}
			}
			if (changed.size() > MAX_CHANGES) {
				throw ProfileService.bad("picks: at most " + MAX_CHANGES + " changes at once");
			}
			// 조합은 새 경기끼리만, 한 번에 다 (일부만 바뀐 재전송이나 저장된 예측을 조합에 넣는 것은 막는다).
			// 바뀐 것이 없으면(같은 요청을 다시 보냄) 그냥 통과
			if (combo && !changed.isEmpty() && (changed.size() != wanted.size()
					|| changed.stream().anyMatch((w) -> existing.containsKey(w.matchId())))) {
				throw conflict("combo: only new picks");
			}
			// 주요 매치인지·보상 배수는 요청 앞의 경기 요약으로, 상태·킥오프는 잠근 뒤 DB에서 다시 읽어 잠근 뒤의 시각과 비교한다(리뷰 ⑦:
			// 잠금을 기다린 동안 킥오프가 지나거나 연기돼도 저장되던 길)
			Map<Integer, MatchState> states = matchStates(changed);
			Map<Wanted, BigDecimal> multipliers = new LinkedHashMap<>();
			for (Wanted w : changed) {
				MatchSummary m = featured.get(w.matchId());
				MatchState s = states.get(w.matchId());
				Existing e = existing.get(w.matchId());
				if (m == null || s == null || !OPEN.contains(s.status()) || !s.kickoffAt().isAfter(now)
						|| (e != null && !"pending".equals(e.status()))) {
					throw conflict("match " + w.matchId() + ": closed");
				}
				if (e != null && e.comboId() != null) {
					throw conflict("match " + w.matchId() + ": in combo");
				}
				BigDecimal multiplier = (m.prediction() == null) ? null
						: m.prediction().multiplier().of(Outcome.valueOf(w.choice()));
				if (multiplier == null) {
					throw conflict("match " + w.matchId() + ": no prediction");
				}
				multipliers.put(w, multiplier);
			}
			if (combo && !changed.isEmpty()) {
				return saveCombo(account, profileId, changed, multipliers, featured);
			}
			int cost = 0;
			int refund = 0;
			for (Wanted w : changed) {
				cost += w.stake();
				Existing e = existing.get(w.matchId());
				refund += (e != null) ? e.stake() : 0;
			}
			if (cost - refund > account.balance) {
				throw conflict(Account.INSUFFICIENT);
			}
			// 환불 먼저 → 차감 (중간 잔액이 0 밑으로 가지 않게)
			for (Wanted w : changed) {
				Existing e = existing.get(w.matchId());
				if (e != null) {
					account.add("refund", "예측 변경 · " + label(featured.get(w.matchId())) + " 참여 포인트 반환", e.stake(), null);
				}
			}
			for (Wanted w : changed) {
				MatchSummary m = featured.get(w.matchId());
				account.add("pick", "예측 · " + label(m), -w.stake(), null);
				Existing e = existing.get(w.matchId());
				if (e != null) {
					jdbc.update("UPDATE game_picks SET choice = ?, stake = ?, multiplier = ?, picked_at = ? WHERE pick_id = ?",
							w.choice(), w.stake(), multipliers.get(w), Account.at(now), e.pickId());
				}
				else {
					jdbc.update("""
							INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, picked_at)
							VALUES (?, ?, ?, ?, ?, ?)
							""", profileId, w.matchId(), w.choice(), w.stake(), multipliers.get(w), Account.at(now));
				}
			}
			if (!changed.isEmpty()) {
				account.markFirstPick();
			}
			return new Saved(account.balance, picks(profileId, false));
		});
	}

	/** 새 경기 여러 개를 하나의 조합으로: 참여 포인트 한 번, 배수는 곱 (잠금 안, 검사는 끝난 뒤) */
	private Saved saveCombo(Account account, long profileId, List<Wanted> legs, Map<Wanted, BigDecimal> multipliers,
			Map<Integer, MatchSummary> featured) {
		int stake = legs.get(0).stake();
		if (stake > account.balance) {
			throw conflict(Account.INSUFFICIENT);
		}
		BigDecimal multiplier = comboMultiplier(new ArrayList<>(multipliers.values()));
		Instant now = account.now;
		account.add("pick", "조합 예측 · " + label(featured.get(legs.get(0).matchId())) + " 외 " + (legs.size() - 1) + "경기 (×"
				+ multiplier.toPlainString() + ")", -stake, null);
		Long comboId = jdbc.queryForObject("""
				INSERT INTO game_combos (profile_id, stake, multiplier, picked_at) VALUES (?, ?, ?, ?) RETURNING combo_id
				""", Long.class, profileId, stake, multiplier, Account.at(now));
		for (Wanted w : legs) {
			jdbc.update("""
					INSERT INTO game_picks (profile_id, match_id, choice, stake, multiplier, picked_at, combo_id)
					VALUES (?, ?, ?, ?, ?, ?, ?)
					""", profileId, w.matchId(), w.choice(), stake, multipliers.get(w), Account.at(now), comboId);
		}
		account.markFirstPick();
		return new Saved(account.balance, picks(profileId, false));
	}

	/** 400 검사: {picks: {경기id: {choice, stake}}, combo?: true}. picks가 없으면 빈 묶음(C1) */
	private static Parsed parse(JsonNode body) {
		JsonNode comboNode = (body == null) ? null : body.get("combo");
		boolean combo = comboNode != null && comboNode.isBoolean() && comboNode.booleanValue();
		JsonNode picks = (body == null) ? null : body.get("picks");
		if (picks == null || picks.isNull()) {
			return new Parsed(List.of(), combo);
		}
		if (!picks.isObject()) {
			throw ProfileService.bad("picks: an object of matchId: {choice, stake}");
		}
		if (picks.size() > MAX_ENTRIES) {
			throw ProfileService.bad("picks: at most " + MAX_ENTRIES + " matches");
		}
		List<Wanted> out = new ArrayList<>();
		Iterator<Map.Entry<String, JsonNode>> it = picks.properties().iterator();
		while (it.hasNext()) {
			Map.Entry<String, JsonNode> e = it.next();
			if (!MATCH_ID.matcher(e.getKey()).matches() || Long.parseLong(e.getKey()) > Integer.MAX_VALUE) {
				throw ProfileService.bad("picks: match id must be a number");
			}
			String choice = ProfileService.text(e.getValue(), "choice");
			if (!List.of("HOME", "DRAW", "AWAY").contains(choice)) {
				throw ProfileService.bad("choice must be HOME, DRAW or AWAY");
			}
			Integer stake = stake(e.getValue());
			if (stake == null || !STAKE.allows(stake)) {
				throw ProfileService.bad(STAKE.message());
			}
			out.add(new Wanted(Integer.parseInt(e.getKey()), choice, stake));
		}
		return new Parsed(out, combo);
	}

	/** C1 Number(b.stake): 숫자나 숫자 문자열 */
	private static Integer stake(JsonNode value) {
		JsonNode n = (value == null) ? null : value.get("stake");
		if (n == null) {
			return null;
		}
		if (n.isIntegralNumber() && n.canConvertToInt()) {
			return n.intValue();
		}
		// 다섯 자리까지(50,000P). 범위는 STAKE가 본다
		if (n.isString() && n.stringValue().matches("[0-9]{1,5}")) {
			return Integer.valueOf(n.stringValue());
		}
		return null;
	}

	private record MatchState(String status, Instant kickoffAt) {
	}

	/** 바뀐 항목 경기의 지금 상태·킥오프 (트랜잭션 안, 잠근 뒤) */
	private Map<Integer, MatchState> matchStates(List<Wanted> changed) {
		Map<Integer, MatchState> out = new HashMap<>();
		if (changed.isEmpty()) {
			return out;
		}
		Integer[] ids = changed.stream().map(Wanted::matchId).toArray(Integer[]::new);
		jdbc.query("SELECT match_id, status, kickoff_at FROM matches WHERE match_id = ANY (?::int[])", (rs) -> {
			out.put(rs.getInt(1), new MatchState(rs.getString(2), rs.getTimestamp(3).toInstant()));
		}, (Object) ids);
		return out;
	}

	private Map<Integer, Existing> existing(long profileId) {
		Map<Integer, Existing> out = new LinkedHashMap<>();
		jdbc.query("SELECT match_id, pick_id, choice, stake, status, combo_id FROM game_picks WHERE profile_id = ?", (rs) -> {
			out.put(rs.getInt(1), new Existing(rs.getLong(2), rs.getString(3), rs.getInt(4), rs.getString(5),
					rs.getObject(6, Long.class)));
		}, profileId);
		return out;
	}

	/** 경기 id(문자열) → 내 예측. pendingOnly면 대기 중인 것만(/api/game myPicks) */
	Map<String, Pick> picks(long profileId, boolean pendingOnly) {
		Map<String, Pick> out = new LinkedHashMap<>();
		jdbc.query("SELECT p.match_id, p.choice, p.stake, p.multiplier, p.status, p.picked_at, p.combo_id, c.multiplier, "
				+ "c.status FROM game_picks p LEFT JOIN game_combos c ON c.combo_id = p.combo_id WHERE p.profile_id = ?"
				+ (pendingOnly ? " AND p.status = 'pending'" : "") + " ORDER BY p.match_id", (rs) -> {
					out.put(Integer.toString(rs.getInt(1)), new Pick(rs.getString(2), rs.getInt(3), rs.getBigDecimal(4),
							rs.getString(5), rs.getTimestamp(6).toInstant(), rs.getObject(7, Long.class), rs.getBigDecimal(8),
							rs.getString(9)));
				}, profileId);
		return out;
	}

	SeasonPick seasonPick(long profileId) {
		return jdbc.query("""
				SELECT team_id, name, stake, multiplier, status, picked_at FROM game_season_picks
				WHERE profile_id = ? AND season = ?
				""", (rs) -> rs.next() ? new SeasonPick(rs.getInt(1), rs.getString(2), rs.getInt(3), rs.getBigDecimal(4),
				rs.getString(5), rs.getTimestamp(6).toInstant()) : null, profileId, season);
	}

	/**
	 * 검사 순서(C1): 400 teamId → 400 stake → 409 마감 → (같으면 그대로) → 409 포인트 부족.
	 * <p>
	 * <b>저장된 것과 같은 팀·같은 포인트는 그 팀이 지금 선택지에 없어도 그대로 통과한다</b>(11-30): 저장한 팀이 나중에 상위 7팀 밖으로
	 * 밀려나도 재전송이 400이 되지 않게(경기 예측의 '같은 항목은 그냥 통과'와 같은 뜻). 그 팀으로 포인트만 바꾸는 것은 400(새로 고를 수
	 * 없다). 선택지에 없는 팀은 잠그기 전에 저장된 것을 읽어 보고, 같지 않으면 바로 400이다(400이 409보다 먼저인 순서 그대로). 같으면
	 * 잠근 뒤 마감 409 → 다시 같은지 본다(그사이 바뀌었으면 400)
	 */
	SeasonSaved saveSeasonPick(long profileId, JsonNode body) {
		Integer teamId = integer(body, "teamId");
		if (teamId == null) {
			throw ProfileService.bad("teamId: invalid");
		}
		Integer stake = integer(body, "stake");
		SeasonOptions.Option option = seasonOptions.current().stream()
			.filter((o) -> o.teamId() == teamId)
			.findFirst()
			.orElse(null);
		// 저장된 참여 포인트는 늘 STAKE 안이라(옛 목록 값도), 틀린 stake는 '같은 것'이 아니다(teamId 400이 stake 400보다 먼저, 그대로)
		if (option == null && (stake == null || !same(seasonPick(profileId), teamId, stake))) {
			throw ProfileService.bad("teamId: invalid");
		}
		if (stake == null || !STAKE.allows(stake)) {
			throw ProfileService.bad(STAKE.message());
		}
		return upkeep.withAccount(profileId, (account) -> {
			// 마감은 잠근 뒤의 시각으로 본다(리뷰 ⑦). 마감 409면 upkeep도 함께 되돌린다
			if (!account.now.isBefore(props.seasonDeadlineInstant())) {
				throw conflict("season pick: closed");
			}
			SeasonPick prev = seasonPick(profileId);
			if (same(prev, teamId, stake)) {
				// 바꿀 것은 없어도 upkeep이 방금 한 정산·주간 지급은 withAccount가 저장한다
				return new SeasonSaved(account.balance, prev);
			}
			if (option == null) {
				// 잠그기 전에는 저장된 것과 같았는데 그사이 다른 요청이 바꿨다
				throw ProfileService.bad("teamId: invalid");
			}
			int refund = (prev != null && "pending".equals(prev.status())) ? prev.stake() : 0;
			if (stake - refund > account.balance) {
				throw conflict(Account.INSUFFICIENT);
			}
			if (refund > 0) {
				account.add("refund", "시즌 특별 예측 변경 · 참여 포인트 반환", refund, null);
			}
			account.add("pick", "시즌 특별 예측 · " + option.name() + " 우승", -stake, null);
			jdbc.update("""
					INSERT INTO game_season_picks (profile_id, season, team_id, name, stake, multiplier, picked_at)
					VALUES (?, ?, ?, ?, ?, ?, ?)
					ON CONFLICT (profile_id, season) DO UPDATE SET team_id = EXCLUDED.team_id, name = EXCLUDED.name,
					    stake = EXCLUDED.stake, multiplier = EXCLUDED.multiplier, status = 'pending', picked_at = EXCLUDED.picked_at
					""", profileId, season, option.teamId(), option.name(), stake, option.multiplier(), Account.at(account.now));
			account.markFirstPick();
			return new SeasonSaved(account.balance, seasonPick(profileId));
		});
	}

	private static boolean same(SeasonPick saved, int teamId, int stake) {
		return saved != null && saved.teamId() == teamId && saved.stake() == stake;
	}

	/** C1 Number(x): 정수나 정수 문자열, 아니면 null */
	private static Integer integer(JsonNode body, String field) {
		JsonNode n = (body == null) ? null : body.get(field);
		if (n == null) {
			return null;
		}
		if (n.isIntegralNumber() && n.canConvertToInt()) {
			return n.intValue();
		}
		if (n.isString() && n.stringValue().matches("[0-9]{1,9}")) {
			return Integer.valueOf(n.stringValue());
		}
		return null;
	}

	private static ResponseStatusException conflict(String detail) {
		return new ResponseStatusException(HttpStatus.CONFLICT, detail);
	}

}
