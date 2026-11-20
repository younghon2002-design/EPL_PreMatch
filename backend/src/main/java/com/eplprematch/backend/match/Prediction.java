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

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import tools.jackson.databind.JsonNode;

/**
 * 예측 표시 행. features(jsonb)는 모델이 계산에 쓴 값이고 모양을 정하지 않아 JsonNode로 읽는다(9-a: API에 그대로 내보낸다.
 * 키는 camelCase, 홈·원정이 있는 값은 끝에 Home/Away. 예: elo-baseline-v1은 eloHome·eloAway·eloDiff)
 */
@Entity
@Table(name = "predictions")
@IdClass(Prediction.Key.class)
public class Prediction {

	@Id
	@Column(name = "match_id")
	private Integer matchId;

	@Id
	@Column(name = "model_version", length = 40)
	private String modelVersion;

	@Column(name = "p_home", nullable = false, precision = 5, scale = 4)
	private BigDecimal pHome;

	@Column(name = "p_draw", nullable = false, precision = 5, scale = 4)
	private BigDecimal pDraw;

	@Column(name = "p_away", nullable = false, precision = 5, scale = 4)
	private BigDecimal pAway;

	@Column(name = "predicted_at", nullable = false)
	private Instant predictedAt;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "features")
	private JsonNode features;

	protected Prediction() {
	}

	public Integer getMatchId() {
		return matchId;
	}

	public String getModelVersion() {
		return modelVersion;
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

	public Instant getPredictedAt() {
		return predictedAt;
	}

	public JsonNode getFeatures() {
		return features;
	}

	public static class Key implements Serializable {

		private Integer matchId;

		private String modelVersion;

		protected Key() {
		}

		@Override
		public boolean equals(Object o) {
			return o instanceof Key k && Objects.equals(matchId, k.matchId) && Objects.equals(modelVersion, k.modelVersion);
		}

		@Override
		public int hashCode() {
			return Objects.hash(matchId, modelVersion);
		}

	}

}
