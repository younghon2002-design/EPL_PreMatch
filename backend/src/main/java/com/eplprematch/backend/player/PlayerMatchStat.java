package com.eplprematch.backend.player;

import java.io.Serializable;
import java.math.BigDecimal;
import java.util.Objects;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;

/**
 * 경기별 선수 기록 (FPL). team_id는 그 경기 당시 소속이라 지금 소속(players.team_id)과 다를 수 있다.
 */
@Entity
@Table(name = "player_match_stats")
@IdClass(PlayerMatchStat.Key.class)
public class PlayerMatchStat {

	@Id
	@Column(name = "player_id")
	private Integer playerId;

	@Id
	@Column(name = "match_id")
	private Integer matchId;

	@Column(name = "team_id", nullable = false)
	private Integer teamId;

	@Column(nullable = false)
	private boolean started;

	@Column(nullable = false)
	private Short minutes;

	@Column(nullable = false)
	private Short goals;

	@Column(nullable = false)
	private Short assists;

	@Column(name = "yellow_cards", nullable = false)
	private Short yellowCards;

	@Column(name = "red_cards", nullable = false)
	private Short redCards;

	@Column(nullable = false)
	private Short saves;

	private Short bps;

	@Column(precision = 4, scale = 2)
	private BigDecimal xg;

	@Column(precision = 4, scale = 2)
	private BigDecimal xa;

	protected PlayerMatchStat() {
	}

	public Integer getPlayerId() {
		return playerId;
	}

	public Integer getMatchId() {
		return matchId;
	}

	public Integer getTeamId() {
		return teamId;
	}

	public boolean isStarted() {
		return started;
	}

	public Short getMinutes() {
		return minutes;
	}

	public Short getGoals() {
		return goals;
	}

	public Short getAssists() {
		return assists;
	}

	public Short getYellowCards() {
		return yellowCards;
	}

	public Short getRedCards() {
		return redCards;
	}

	public Short getSaves() {
		return saves;
	}

	public Short getBps() {
		return bps;
	}

	public BigDecimal getXg() {
		return xg;
	}

	public BigDecimal getXa() {
		return xa;
	}

	public static class Key implements Serializable {

		private Integer playerId;

		private Integer matchId;

		protected Key() {
		}

		@Override
		public boolean equals(Object o) {
			return o instanceof Key k && Objects.equals(playerId, k.playerId) && Objects.equals(matchId, k.matchId);
		}

		@Override
		public int hashCode() {
			return Objects.hash(playerId, matchId);
		}

	}

}
