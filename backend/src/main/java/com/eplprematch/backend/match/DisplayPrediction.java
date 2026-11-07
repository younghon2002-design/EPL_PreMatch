package com.eplprematch.backend.match;

import java.math.BigDecimal;
import java.time.Instant;

/**
 * 화면에 보여주는 확률 하나 (경기 목록, 팀 상세·선수 페이지 남은 경기, 경기 상세 match.prediction). 고르는 규칙은
 * DisplayPredictionService.
 */
public record DisplayPrediction(String modelVersion, BigDecimal pHome, BigDecimal pDraw, BigDecimal pAway,
		Instant predictedAt) {

	static DisplayPrediction from(Prediction p) {
		return new DisplayPrediction(p.getModelVersion(), p.getPHome(), p.getPDraw(), p.getPAway(), p.getPredictedAt());
	}

}
