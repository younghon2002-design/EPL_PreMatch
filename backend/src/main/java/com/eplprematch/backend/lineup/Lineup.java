package com.eplprematch.backend.lineup;

import java.io.Serializable;
import java.time.Instant;
import java.util.List;
import java.util.Objects;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

/**
 * 예상(predicted)·공식(official)·실제(actual) 선발. players(jsonb)는 Hibernate JSON 매퍼(Jackson 3)로 읽는다.
 */
@Entity
@Table(name = "lineups")
@IdClass(Lineup.Key.class)
public class Lineup {

	@Id
	@Column(name = "match_id")
	private Integer matchId;

	@Id
	@Column(name = "team_id")
	private Integer teamId;

	@Id
	@Column(length = 10)
	private String kind;

	@Column(length = 10)
	private String formation;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(nullable = false)
	private List<Slot> players;

	@Column(nullable = false, length = 20)
	private String method;

	@Column(name = "hit_count")
	private Short hitCount;

	@Column(name = "created_at", nullable = false)
	private Instant createdAt;

	protected Lineup() {
	}

	public Integer getMatchId() {
		return matchId;
	}

	public Integer getTeamId() {
		return teamId;
	}

	public String getKind() {
		return kind;
	}

	public String getFormation() {
		return formation;
	}

	public List<Slot> getPlayers() {
		return players;
	}

	public String getMethod() {
		return method;
	}

	public Short getHitCount() {
		return hitCount;
	}

	public Instant getCreatedAt() {
		return createdAt;
	}

	/**
	 * jsonb 원소 {player_id, line, order, badge, grid}. line = GKP·DEF·MID·FWD 줄, badge = 경고 배지(없으면 null), grid =
	 * API-Football 경기장 위치 "행:열"(공식·실제 선발만, 없으면 null). 모르는 키는 무시한다: 적재 쪽이 키를 더 넣어도 읽기가
	 * 실패하지 않게(Hibernate JSON 매퍼는 기본으로 모르는 키에서 실패한다, 3-3a)
	 */
	@JsonIgnoreProperties(ignoreUnknown = true)
	public record Slot(@JsonProperty("player_id") Integer playerId, String line, Integer order, String badge,
			String grid) {

	}

	public static class Key implements Serializable {

		private Integer matchId;

		private Integer teamId;

		private String kind;

		protected Key() {
		}

		@Override
		public boolean equals(Object o) {
			return o instanceof Key k && Objects.equals(matchId, k.matchId) && Objects.equals(teamId, k.teamId)
					&& Objects.equals(kind, k.kind);
		}

		@Override
		public int hashCode() {
			return Objects.hash(matchId, teamId, kind);
		}

	}

}
