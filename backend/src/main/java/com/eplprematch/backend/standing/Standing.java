package com.eplprematch.backend.standing;

import java.io.Serializable;
import java.time.Instant;
import java.util.Objects;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;

@Entity
@Table(name = "standings")
@IdClass(Standing.Key.class)
public class Standing {

	@Id
	private Short season;

	@Id
	@Column(name = "team_id")
	private Integer teamId;

	@Column(nullable = false)
	private Short position;

	@Column(nullable = false)
	private Short played;

	@Column(nullable = false)
	private Short won;

	@Column(nullable = false)
	private Short draw;

	@Column(nullable = false)
	private Short lost;

	@Column(name = "goals_for", nullable = false)
	private Short goalsFor;

	@Column(name = "goals_against", nullable = false)
	private Short goalsAgainst;

	@Column(name = "goal_diff", nullable = false)
	private Short goalDiff;

	@Column(nullable = false)
	private Short points;

	@Column(length = 20)
	private String form;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	protected Standing() {
	}

	public Short getSeason() {
		return season;
	}

	public Integer getTeamId() {
		return teamId;
	}

	public Short getPosition() {
		return position;
	}

	public Short getPlayed() {
		return played;
	}

	public Short getWon() {
		return won;
	}

	public Short getDraw() {
		return draw;
	}

	public Short getLost() {
		return lost;
	}

	public Short getGoalsFor() {
		return goalsFor;
	}

	public Short getGoalsAgainst() {
		return goalsAgainst;
	}

	public Short getGoalDiff() {
		return goalDiff;
	}

	public Short getPoints() {
		return points;
	}

	public String getForm() {
		return form;
	}

	public Instant getUpdatedAt() {
		return updatedAt;
	}

	public static class Key implements Serializable {

		private Short season;

		private Integer teamId;

		protected Key() {
		}

		@Override
		public boolean equals(Object o) {
			return o instanceof Key k && Objects.equals(season, k.season) && Objects.equals(teamId, k.teamId);
		}

		@Override
		public int hashCode() {
			return Objects.hash(season, teamId);
		}

	}

}
