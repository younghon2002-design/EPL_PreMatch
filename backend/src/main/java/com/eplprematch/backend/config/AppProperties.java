package com.eplprematch.backend.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * app.season: 현재 시즌(시작 연도), app.prediction.model-version: 화면에 보여줄 예측 모델.
 */
@ConfigurationProperties("app")
public record AppProperties(@DefaultValue("2026") int season, @DefaultValue Prediction prediction) {

	public record Prediction(@DefaultValue("elo-baseline-v1") String modelVersion) {
	}

}
