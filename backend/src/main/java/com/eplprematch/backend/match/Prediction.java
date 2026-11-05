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

// features(jsonb)는 2-2a에서 쓰지 않아 매핑하지 않는다 (확장 4에서 추가)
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
