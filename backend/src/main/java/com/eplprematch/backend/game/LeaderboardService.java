package com.eplprematch.backend.game;

import java.math.BigDecimal;
import java.util.List;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import com.eplprematch.backend.match.DisplayPrediction;
import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.match.Outcome;
import com.eplprematch.backend.match.RewardMultiplier;

/**
 * 예측 순이익 랭킹 (C1 leaderboard의 server 모양). 순이익 = 정산된 예측의 받은 포인트 − 참여 포인트(출석·시작 보상 제외).
 * <ul>
 * <li>참여자 = 예측을 한 번이라도 저장한 프로필. 부하 테스트(k6) 프로필은 빼고 센다</li>
 * <li>순위는 공동 순위(1, 1, 3): 1 + 나보다 순이익이 큰 사람 수. top은 상위 TOP명(같으면 먼저 시작한 사람)</li>
 * <li>모델 기준선: 이번 시즌 끝난 경기(FINISHED·AWARDED, 점수 있음: 사용자 정산과 같은 경기)마다 표시용 예측의 가장 높은 결과(같으면
 * HOME → DRAW → AWAY)에 50P를 썼다고 계산한 순이익. 지급은 예측과 같은 정수식</li>
 * <li>aboveModel = 모델보다 순이익이 큰 참여자 수 = model.rank − 1</li>
 * </ul>
 */
@Service
class LeaderboardService {

	/** 상위 몇 명 (11-30 새 게임 화면: 10 → 50) */
	static final int TOP = 50;

	static final int MODEL_STAKE = 50;

	static final String SCOPE = "server";

	private final JdbcTemplate jdbc;

	LeaderboardService(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	record Row(int rank, String name, int profit) {
	}

	record Model(String name, int profit, int stake, int rank) {
	}

	record Mine(String name, int profit, Integer rank) {
	}

	record Board(String scope, int participants, List<Row> top, Model model, Mine me, int aboveModel,
			Boolean meAboveModel) {
	}

	/** modelProfit: 모델 기준선 순이익(modelProfit(이번 시즌 경기), GameReadCache가 서버마다 잠깐 기억한다). 참여자 줄은 늘 DB에서 */
	Board board(Long profileId, int modelProfit) {
		int participants = jdbc.queryForObject(
				"SELECT count(*) FROM game_profiles WHERE first_pick_at IS NOT NULL AND NOT load_test", Integer.class);
		List<Row> top = jdbc.query("""
				SELECT rank() OVER (ORDER BY profit DESC) AS r, nickname, profit FROM game_profiles
				WHERE first_pick_at IS NOT NULL AND NOT load_test
				ORDER BY profit DESC, created_at, profile_id LIMIT ?
				""", (rs, n) -> new Row(rs.getInt(1), rs.getString(2), rs.getInt(3)), TOP);
		int aboveModel = above(modelProfit);
		Model model = new Model(Nicknames.MODEL_NAME, modelProfit, MODEL_STAKE, aboveModel + 1);
		Mine me = (profileId == null) ? null : mine(profileId);
		return new Board(SCOPE, participants, top, model, me, aboveModel,
				(me == null) ? null : me.profit() > modelProfit);
	}

	/** 랭킹 참여자 중 순이익이 profit보다 큰 사람 수 */
	int above(int profit) {
		return jdbc.queryForObject(
				"SELECT count(*) FROM game_profiles WHERE first_pick_at IS NOT NULL AND NOT load_test AND profit > ?",
				Integer.class, profit);
	}

	private Mine mine(long profileId) {
		return jdbc.query("SELECT nickname, profit, first_pick_at IS NOT NULL AND NOT load_test FROM game_profiles WHERE profile_id = ?",
				(rs) -> {
					if (!rs.next()) {
						return null;
					}
					int profit = rs.getInt(2);
					return new Mine(rs.getString(1), profit, rs.getBoolean(3) ? above(profit) + 1 : null);
				}, profileId);
	}

	static int modelProfit(List<MatchSummary> seasonMatches) {
		int sum = 0;
		for (MatchSummary m : seasonMatches) {
			Outcome actual = Outcome.of(m.homeScore(), m.awayScore());
			DisplayPrediction p = m.prediction();
			if (!SettlementService.SCORED.contains(m.status()) || actual == null || p == null) {
				continue;
			}
			Outcome pick = Outcome.mostLikely(p.pHome(), p.pDraw(), p.pAway());
			BigDecimal multiplier = p.multiplier().of(pick);
			sum -= MODEL_STAKE;
			if (pick == actual && multiplier != null) {
				sum += RewardMultiplier.payout(MODEL_STAKE, multiplier);
			}
		}
		return sum;
	}

}
