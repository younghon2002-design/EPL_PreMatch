package com.eplprematch.backend.prediction;

import java.io.Serializable;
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
 * 팀원 모델 결과 파일 한 개 (V9 model_results, load_to_rds/model_results.py). payload는 파일 그대로이고 모양을 정하지 않아
 * JsonNode로 읽는다(적재가 팀 객체를 teams 값으로 덮고 fixtureId 옆에 우리 matchId를 붙였다).
 */
@Entity
@Table(name = "model_results")
@IdClass(ModelResult.Key.class)
public class ModelResult {

	@Id
	@Column(name = "kind", length = 20)
	private String kind;

	@Id
	@Column(name = "model_version", length = 40)
	private String modelVersion;

	@Id
	@Column(name = "generated_at")
	private Instant generatedAt;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "payload", nullable = false)
	private JsonNode payload;

	protected ModelResult() {
	}

	public String getKind() {
		return kind;
	}

	public String getModelVersion() {
		return modelVersion;
	}

	public Instant getGeneratedAt() {
		return generatedAt;
	}

	public JsonNode getPayload() {
		return payload;
	}

	public static class Key implements Serializable {

		private String kind;

		private String modelVersion;

		private Instant generatedAt;

		protected Key() {
		}

		@Override
		public boolean equals(Object o) {
			return o instanceof Key k && Objects.equals(kind, k.kind) && Objects.equals(modelVersion, k.modelVersion)
					&& Objects.equals(generatedAt, k.generatedAt);
		}

		@Override
		public int hashCode() {
			return Objects.hash(kind, modelVersion, generatedAt);
		}

	}

}
