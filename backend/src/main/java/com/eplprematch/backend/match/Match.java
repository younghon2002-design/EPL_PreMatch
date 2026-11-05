package com.eplprematch.backend.match;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "matches")
public class Match {

	@Id
	@Column(name = "match_id")
	private Integer matchId;

	@Column(nullable = false)
	private Short season;

	@Column(nullable = false)
	private Short matchday;

	@Column(name = "kickoff_at", nullable = false)
	private Instant kickoffAt;

	@Column(name = "home_team_id", nullable = false)
	private Integer homeTeamId;

	@Column(name = "away_team_id", nullable = false)
	private Integer awayTeamId;

	@Column(nullable = false, length = 20)
	private String status;

	@Column(name = "home_score")
	private Short homeScore;

	@Column(name = "away_score")
	private Short awayScore;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	protected Match() {
	}

	public Integer getMatchId() {
		return matchId;
	}

	public Short getSeason() {
		return season;
	}

	public Short getMatchday() {
		return matchday;
	}

	public Instant getKickoffAt() {
		return kickoffAt;
	}

	public Integer getHomeTeamId() {
		return homeTeamId;
	}

	public Integer getAwayTeamId() {
		return awayTeamId;
	}

	public String getStatus() {
		return status;
	}

	public Short getHomeScore() {
		return homeScore;
	}

	public Short getAwayScore() {
		return awayScore;
	}

	public Instant getUpdatedAt() {
		return updatedAt;
	}

}
