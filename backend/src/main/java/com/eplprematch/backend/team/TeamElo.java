package com.eplprematch.backend.team;

import java.io.Serializable;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Objects;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;

/**
 * 날짜별 팀 Elo. 지금은 API에서 쓰지 않고, 스키마 검증(ddl-auto=validate)과 이후 기준선 연결용으로 매핑만 해 둔다.
 */
@Entity
@Table(name = "team_elo")
@IdClass(TeamElo.Key.class)
public class TeamElo {

	@Id
	@Column(name = "team_id")
	private Integer teamId;

	@Id
	@Column(name = "rating_date")
	private LocalDate ratingDate;

	@Column(nullable = false, precision = 7, scale = 2)
	private BigDecimal elo;

	protected TeamElo() {
	}

	public Integer getTeamId() {
		return teamId;
	}

	public LocalDate getRatingDate() {
		return ratingDate;
	}

	public BigDecimal getElo() {
		return elo;
	}

	public static class Key implements Serializable {

		private Integer teamId;

		private LocalDate ratingDate;

		protected Key() {
		}

		@Override
		public boolean equals(Object o) {
			return o instanceof Key k && Objects.equals(teamId, k.teamId) && Objects.equals(ratingDate, k.ratingDate);
		}

		@Override
		public int hashCode() {
			return Objects.hash(teamId, ratingDate);
		}

	}

}
