package com.eplprematch.backend.match;

import java.math.BigDecimal;
import java.time.Instant;

import tools.jackson.databind.JsonNode;

/**
 * 화면에 보여주는 확률 하나 (경기 목록, 팀 상세·선수 페이지 남은 경기, 경기 상세 match.prediction). 고르는 규칙은
 * DisplayPredictionService. features는 그 행의 predictions.features(jsonb) 그대로이고 없으면 null(9-a).
 * multiplier는 이 확률로 계산한 지금의 예측 게임 보상 배수 {home, draw, away}(C2, RewardMultiplier). 예측을 저장하면 그때 값이
 * 예측에 고정되므로 나중에 확률이 바뀌어도 저장된 예측의 배수는 그대로다
 */
public record DisplayPrediction(String modelVersion, BigDecimal pHome, BigDecimal pDraw, BigDecimal pAway,
		Instant predictedAt, JsonNode features, RewardMultiplier multiplier) {

	public DisplayPrediction(String modelVersion, BigDecimal pHome, BigDecimal pDraw, BigDecimal pAway, Instant predictedAt,
			JsonNode features) {
		this(modelVersion, pHome, pDraw, pAway, predictedAt, features, RewardMultiplier.of(pHome, pDraw, pAway));
	}

	static DisplayPrediction from(Prediction p) {
		return new DisplayPrediction(p.getModelVersion(), p.getPHome(), p.getPDraw(), p.getPAway(), p.getPredictedAt(),
				p.getFeatures());
	}

}
