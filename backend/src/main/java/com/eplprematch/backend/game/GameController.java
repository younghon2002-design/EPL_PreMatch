package com.eplprematch.backend.game;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import tools.jackson.databind.JsonNode;

import com.eplprematch.backend.match.DisplayPrediction;
import com.eplprematch.backend.match.MatchService;
import com.eplprematch.backend.match.MatchSummary;
import com.eplprematch.backend.match.RewardMultiplier;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 예측 게임 (C2, C1과 같은 주소·모양).
 * <ul>
 * <li>GET /api/game → {participants, round{matchday, matches[경기 요약 + multiplier]}, myPicks{경기id: 예측}(대기 중만),
 * seasonPick, seasonOptions, seasonDeadline, balance, rules, leaderboard, stats}. 프로필 없이도 볼 수 있다(myPicks {},
 * seasonPick·balance null). stats는 아직 정의가 없어 null(결과 화면이 읽는 자리)</li>
 * <li>PUT /api/game/picks {picks: {경기id: {choice, stake}}, combo?: true} → {balance, picks{경기id: 예측}(전부)}. 403 → 401
 * → 429(프로필) → 400 → 409. combo: true면 새 경기 2개 이상을 하나의 조합으로(V21, PickService). 조합에 든 예측은
 * combo·comboMultiplier·comboStatus가 붙는다</li>
 * <li>PUT /api/game/season-pick {teamId, stake} → {balance, seasonPick}. 403 → 401 → 429 → 400 → 409</li>
 * <li>GET /api/game/me → {user{nickname}, balance, profit, rank, participants, modelProfit, picks[{match, choice, stake,
 * multiplier, status, at, payout}](킥오프 최신순), seasonPick}. payout은 상태와 관계없이 '맞히면 받는 포인트'(C1과 같다). 401</li>
 * </ul>
 */
@RestController
class GameController {

	private final GameSessions sessions;

	private final GameGuard guard;

	private final Upkeep upkeep;

	private final MatchService matches;

	private final LeaderboardService boards;

	private final PickService picks;

	private final GameReadCache cache;

	private final GameProperties props;

	private final ProfileService profiles;

	GameController(GameSessions sessions, GameGuard guard, Upkeep upkeep, MatchService matches, LeaderboardService boards,
			PickService picks, GameReadCache cache, GameProperties props, ProfileService profiles) {
		this.sessions = sessions;
		this.guard = guard;
		this.upkeep = upkeep;
		this.matches = matches;
		this.boards = boards;
		this.picks = picks;
		this.cache = cache;
		this.props = props;
		this.profiles = profiles;
	}

	/** 주요 매치 한 경기 = 경기 요약 + 지금의 보상 배수(C1 withMultiplier: 경기 단위 multiplier) */
	record GameMatch(Integer id, Short season, Short matchday, Instant kickoffAt, String status, TeamSummary home,
			TeamSummary away, Short homeScore, Short awayScore, DisplayPrediction prediction, RewardMultiplier multiplier) {

		static GameMatch of(MatchSummary m) {
			return new GameMatch(m.id(), m.season(), m.matchday(), m.kickoffAt(), m.status(), m.home(), m.away(),
					m.homeScore(), m.awayScore(), m.prediction(), (m.prediction() == null) ? null : m.prediction().multiplier());
		}

	}

	record Round(Integer matchday, List<GameMatch> matches) {
	}

	/**
	 * 고를 수 있는 값은 경기 minStake~maxStake의 stakeStep 단위, 시즌 seasonMinStake~seasonMaxStake의 seasonStakeStep 단위(12-09:
	 * 둘 다 10~50,000P, 10P 단위. 화면은 seasonStakeStep이 있으면 범위로 검사한다). defaultStake는 화면의 처음 값(C1과 같다).
	 * stakes·seasonStakes는 12-09 전 화면이 읽는 빠른 선택 목록(PickService.STAKES 주석). seasonMaxMultiplier는 시즌 예측 배수
	 * 상한(SeasonOptions.MAX_MULTIPLIER, 12-1 팀원 화면 요청)
	 */
	record Rules(List<Integer> stakes, int defaultStake, int minStake, int maxStake, int stakeStep,
			List<Integer> seasonStakes, int seasonMinStake, int seasonMaxStake, int seasonStakeStep,
			BigDecimal seasonMaxMultiplier) {
	}

	record Game(int participants, Round round, Map<String, PickService.Pick> myPicks, PickService.SeasonPick seasonPick,
			List<SeasonOptions.Option> seasonOptions, String seasonDeadline, Integer balance, Rules rules,
			LeaderboardService.Board leaderboard, Object stats) {
	}

	static final Rules RULES = new Rules(PickService.STAKES, PickService.DEFAULT_STAKE, PickService.STAKE.min(),
			PickService.STAKE.max(), PickService.STAKE.step(), PickService.SEASON_STAKES, PickService.STAKE.min(),
			PickService.STAKE.max(), PickService.STAKE.step(), SeasonOptions.MAX_MULTIPLIER);

	record User(String nickname) {
	}

	/** 조합에 든 예측이면 combo·comboMultiplier·comboStatus가 있고 payout은 조합이 다 맞았을 때의 지급액이다 */
	record MyPick(MatchSummary match, String choice, int stake, BigDecimal multiplier, String status, Instant at,
			int payout, Long combo, BigDecimal comboMultiplier, String comboStatus) {
	}

	record MyGame(User user, int balance, int profit, Integer rank, int participants, int modelProfit, List<MyPick> picks,
			PickService.SeasonPick seasonPick) {
	}

	@GetMapping("/api/game")
	Game game(HttpServletRequest request, HttpServletResponse response) {
		Optional<GameUser> user = sessions.current(request, response);
		upkeep.beforeBoardRead();
		user.ifPresent(upkeep::beforeOwnRead);
		// 시즌 경기 요약·모델 기준선·시즌 선택지는 서버별 짧은 캐시(리뷰 ⑬). 내 예측·잔액·랭킹 줄은 늘 DB에서
		GameReadCache.Season season = cache.season();
		FeaturedRound.Round round = FeaturedRound.of(season.matches());
		Long profileId = user.map(GameUser::profileId).orElse(null);
		LeaderboardService.Board board = boards.board(profileId, season.modelProfit());
		return new Game(board.participants(), new Round(round.matchday(), round.matches().stream().map(GameMatch::of).toList()),
				(profileId == null) ? Map.of() : picks.picks(profileId, true),
				(profileId == null) ? null : picks.seasonPick(profileId), cache.seasonOptions(), props.seasonDeadline(),
				(profileId == null) ? null : balance(profileId), RULES, board, null);
	}

	@PutMapping("/api/game/picks")
	PickService.Saved savePicks(@RequestBody(required = false) JsonNode body, HttpServletRequest request,
			HttpServletResponse response) {
		guard.sameOrigin(request);
		GameUser user = sessions.require(request, response);
		guard.save(user);
		return picks.savePicks(user.profileId(), body, FeaturedRound.of(matches.search(null, null, null, null)));
	}

	@PutMapping("/api/game/season-pick")
	PickService.SeasonSaved saveSeasonPick(@RequestBody(required = false) JsonNode body, HttpServletRequest request,
			HttpServletResponse response) {
		guard.sameOrigin(request);
		GameUser user = sessions.require(request, response);
		guard.save(user);
		return picks.saveSeasonPick(user.profileId(), body);
	}

	@GetMapping("/api/game/me")
	MyGame myGame(HttpServletRequest request, HttpServletResponse response) {
		GameUser user = sessions.require(request, response);
		upkeep.beforeOwnRead(user);
		GameReadCache.Season season = cache.season();
		Map<Integer, MatchSummary> byId = new java.util.HashMap<>();
		season.matches().forEach((m) -> byId.put(m.id(), m));
		List<MyPick> mine = picks.picks(user.profileId(), false).entrySet().stream()
			.filter((e) -> byId.containsKey(Integer.valueOf(e.getKey())))
			.map((e) -> {
				PickService.Pick p = e.getValue();
				BigDecimal paid = (p.combo() != null) ? p.comboMultiplier() : p.multiplier();
				return new MyPick(byId.get(Integer.valueOf(e.getKey())), p.choice(), p.stake(), p.multiplier(), p.status(),
						p.at(), RewardMultiplier.payout(p.stake(), paid), p.combo(), p.comboMultiplier(), p.comboStatus());
			})
			.sorted(java.util.Comparator.comparing((MyPick p) -> p.match().kickoffAt()).reversed()
				.thenComparing((MyPick p) -> p.match().id()))
			.toList();
		LeaderboardService.Board board = boards.board(user.profileId(), season.modelProfit());
		return new MyGame(new User(board.me().name()), profiles.balance(user.profileId()), board.me().profit(),
				board.me().rank(), board.participants(), board.model().profit(), mine, picks.seasonPick(user.profileId()));
	}

	private Integer balance(long profileId) {
		return profiles.balance(profileId);
	}

}
