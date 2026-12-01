package com.eplprematch.backend.match;

import java.time.Instant;
import java.util.List;

import com.eplprematch.backend.player.UnavailablePlayer;
import com.eplprematch.backend.prediction.Accuracy;
import com.eplprematch.backend.standing.StandingRow;
import com.eplprematch.backend.team.TeamSummary;

import tools.jackson.databind.JsonNode;

/**
 * GET /api/matches/{id}. 값이 없는 부분은 null(목록은 []). predictionHistory는 match.prediction 모델의 확률 변화 기록(9-a,
 * PredictionHistoryService)
 */
public record MatchDetail(MatchInfo match, List<PredictionHistoryService.Point> predictionHistory,
		Sides<List<Scorer>> scorers, Comparison comparison,
		HeadToHead headToHead, Sides<List<UnavailablePlayer>> unavailable, Stats stats, Accuracy modelScore,
		VoteView vote, Result result) {

	/** 경기 요약(목록과 같은 모양, prediction은 표시용 예측) + updatedAt */
	public record MatchInfo(Integer id, Short season, Short matchday, Instant kickoffAt, String status,
			TeamSummary home, TeamSummary away, Short homeScore, Short awayScore, DisplayPrediction prediction,
			Instant updatedAt) {

		static MatchInfo of(MatchSummary s, Instant updatedAt) {
			return new MatchInfo(s.id(), s.season(), s.matchday(), s.kickoffAt(), s.status(), s.home(), s.away(),
					s.homeScore(), s.awayScore(), s.prediction(), updatedAt);
		}

	}

	public record Sides<T>(T home, T away) {

	}

	/** nameKo·photoUrl은 12-1 선수 정보 (선수 행이 없으면 null) */
	public record Scorer(Integer id, String webName, int goals, String nameKo, String photoUrl) {

	}

	/** 두 팀의 순위표 행. 둘 다 없으면 comparison 자체가 null */
	public record Comparison(StandingRow home, StandingRow away) {

	}

	/**
	 * 이 경기 킥오프 이전의 종료된 맞대결 최근 5개(시즌 무관, 최신순). 이 경기 시즌은 matches, 지난 시즌은 fduk_results에서 읽고, 지난
	 * 시즌 행은 id·matchday·prediction이 null이고 kickoffAt은 날짜만 의미가 있다(HeadToHeadService). homeWins·awayWins는 이
	 * 경기의 홈팀·원정팀 기준(과거 경기의 홈·원정과 무관).
	 */
	public record HeadToHead(List<MatchSummary> matches, int homeWins, int draws, int awayWins) {

	}

	/** match_stats 원본 jsonb 그대로 */
	public record Stats(JsonNode home, JsonNode away, Instant fetchedAt) {

	}

	/** open: 상태가 SCHEDULED·TIMED이고 킥오프 전 */
	public record VoteView(int home, int draw, int away, int total, boolean open) {

	}

	/**
	 * FINISHED일 때만. aiPick은 match.prediction(사용자가 본 표시용 예측)의 최대 확률 결과이고 그 예측이 없으면 aiPick·aiHit 모두
	 * null. fanPick은 최다 득표(동률 SPLIT, 0표 null).
	 */
	public record Result(Outcome actual, Outcome aiPick, Boolean aiHit, String fanPick, Boolean fanHit) {

	}

}
