package com.eplprematch.backend.game;

import java.time.Clock;
import java.util.List;

import org.springframework.stereotype.Component;

import com.eplprematch.backend.match.MatchService;
import com.eplprematch.backend.match.MatchSummary;

/**
 * 예측 게임 읽기(/api/game, /api/game/leaderboard, /api/game/me)의 서버별 짧은 캐시 (리뷰 ⑬). 요청마다 시즌 전체 경기 요약·모델
 * 기준선·시즌 시뮬레이션 JSON을 다시 계산하지 않게, 사용자와 무관한 값만 app.game.cache-ttl(기본 10초) 동안 기억한다.
 * <ul>
 * <li>season: 이번 시즌 경기 요약 전부(주요 매치를 고르는 재료, 내 기록의 경기 정보)와 그것으로 계산한 모델 기준선 순이익</li>
 * <li>seasonOptions: 시즌 특별 예측 선택지</li>
 * </ul>
 * 내 예측·잔액·시즌 예측·랭킹 줄(참여자 순이익)은 캐시하지 않는다. 예측·시즌 예측 저장도 캐시를 쓰지 않는다(보상 배수는 저장하는 순간의
 * 값). 그래서 경기 상태·점수·배수 표시는 최대 ttl만큼 늦을 수 있고, 마감은 저장할 때 DB에서 다시 확인한다.
 */
@Component
class GameReadCache {

	record Season(List<MatchSummary> matches, int modelProfit) {
	}

	private final TtlCache<Season> season;

	private final TtlCache<List<SeasonOptions.Option>> options;

	GameReadCache(MatchService matches, SeasonOptions seasonOptions, Clock gameClock, GameProperties props) {
		long ttl = props.cacheTtl().toMillis();
		this.season = new TtlCache<>(ttl, gameClock::millis, () -> {
			List<MatchSummary> all = List.copyOf(matches.search(null, null, null, null));
			return new Season(all, LeaderboardService.modelProfit(all));
		});
		this.options = new TtlCache<>(ttl, gameClock::millis, () -> List.copyOf(seasonOptions.current()));
	}

	Season season() {
		return season.get();
	}

	List<SeasonOptions.Option> seasonOptions() {
		return options.get();
	}

}
