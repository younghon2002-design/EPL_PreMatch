package com.eplprematch.backend.prediction;

/**
 * 모델 성적 (GET /api/predictions/accuracy, 경기 상세 modelScore). 대상이 0경기면 비율·Log Loss는 null.
 * basis는 항상 "live"(9-a): DB에 킥오프 전 계산으로 인정된 예측의 실전 기록이다. 팀원이 1라운드부터 경기 전 예측을 다시
 * 계산한 재현 성적은 GET /api/predictions/performance(basis "replay")다.
 */
public record Accuracy(String modelVersion, String baselineVersion, int season, String basis, Hits accuracy,
		LogLoss logLoss, VsFans vsFans) {

	public static final String LIVE = "live";

	/** 화면 모델의 적중 (적중 = 최대 확률 결과가 실제 결과와 같음) */
	public record Hits(int matchCount, int hits, Double rate) {

	}

	/**
	 * 실제 결과에 준 확률의 -ln 평균 (낮을수록 좋음). betterThanBaseline은 model이 baseline보다 작으면 true. 화면 모델이
	 * 기준선 자체이면 비교할 대상이 없어 null.
	 */
	public record LogLoss(Double model, Double baseline, Boolean betterThanBaseline) {

	}

	/** 같은 경기 집합(화면 모델 예측 있음, 투표 1표 이상, 최다 득표 동률 아님)에서 AI와 팬의 적중 */
	public record VsFans(int matchCount, int aiHits, Double aiRate, int fanHits, Double fanRate) {

	}

}
