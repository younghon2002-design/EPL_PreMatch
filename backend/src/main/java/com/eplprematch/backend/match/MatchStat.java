package com.eplprematch.backend.match;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import tools.jackson.databind.JsonNode;

/**
 * 경기 후 팀 통계 (API-Football). home_stats·away_stats는 원본 항목을 그대로 두므로 모양을 정하지 않고 JsonNode로 읽는다.
 */
@Entity
@Table(name = "match_stats")
public class MatchStat {

	@Id
	@Column(name = "match_id")
	private Integer matchId;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "home_stats", nullable = false)
	private JsonNode homeStats;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "away_stats", nullable = false)
	private JsonNode awayStats;

	@Column(name = "fetched_at", nullable = false)
	private Instant fetchedAt;

	protected MatchStat() {
	}

	public Integer getMatchId() {
		return matchId;
	}

	public JsonNode getHomeStats() {
		return homeStats;
	}

	public JsonNode getAwayStats() {
		return awayStats;
	}

	public Instant getFetchedAt() {
		return fetchedAt;
	}

}
