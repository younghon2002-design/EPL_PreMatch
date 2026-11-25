package com.eplprematch.backend.match;

import java.io.Serializable;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.Objects;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;

/**
 * 예측 이력 한 행 (V9 prediction_history). 팀원 모델은 모든 계산, Elo 기준선은 값이 바뀐 계산이 남는다(load_to_rds).
 * 경기 상세 predictionHistory에 쓰는 열만 매핑한다(features·fixture_id·source_key·loaded_at은 적재 쪽 열).
 */
@Entity
@Table(name = "prediction_history")
@IdClass(PredictionHistory.Key.class)
public class PredictionHistory {

	@Id
	@Column(name = "match_id")
	private Integer matchId;

	@Id
	@Column(name = "model_version", length = 40)
	private String modelVersion;

	@Id
	@Column(name = "predicted_at")
	private Instant predictedAt;

	@Column(name = "p_home", nullable = false, precision = 5, scale = 4)
	private BigDecimal pHome;

	@Column(name = "p_draw", nullable = false, precision = 5, scale = 4)
	private BigDecimal pDraw;

	@Column(name = "p_away", nullable = false, precision = 5, scale = 4)
	private BigDecimal pAway;

	protected PredictionHistory() {
	}

	public Integer getMatchId() {
		return matchId;
	}

	public String getModelVersion() {
		return modelVersion;
	}

	public Instant getPredictedAt() {
		return predictedAt;
	}

	public BigDecimal getPHome() {
		return pHome;
	}

	public BigDecimal getPDraw() {
		return pDraw;
	}

	public BigDecimal getPAway() {
		return pAway;
	}

	public static class Key implements Serializable {

		private Integer matchId;

		private String modelVersion;

		private Instant predictedAt;

		protected Key() {
		}

		@Override
		public boolean equals(Object o) {
			return o instanceof Key k && Objects.equals(matchId, k.matchId) && Objects.equals(modelVersion, k.modelVersion)
					&& Objects.equals(predictedAt, k.predictedAt);
		}

		@Override
		public int hashCode() {
			return Objects.hash(matchId, modelVersion, predictedAt);
		}

	}

}
