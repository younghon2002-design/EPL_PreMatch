package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "players")
public class Player {

	@Id
	@Column(name = "player_id")
	private Integer playerId;

	@Column(name = "team_id", nullable = false)
	private Integer teamId;

	@Column(name = "web_name", nullable = false, length = 50)
	private String webName;

	@Column(length = 3)
	private String position;

	@JdbcTypeCode(SqlTypes.CHAR)
	@Column(length = 1)
	private String status;

	private String news;

	@Column(name = "news_added_at")
	private Instant newsAddedAt;

	@Column(name = "chance_of_playing_next")
	private Short chanceOfPlayingNext;

	@Column(nullable = false)
	private Integer minutes;

	@Column(nullable = false)
	private Short starts;

	@Column(nullable = false)
	private Short goals;

	@Column(nullable = false)
	private Short assists;

	@Column(name = "clean_sheets", nullable = false)
	private Short cleanSheets;

	@Column(name = "yellow_cards", nullable = false)
	private Short yellowCards;

	@Column(name = "red_cards", nullable = false)
	private Short redCards;

	@Column(nullable = false)
	private Short saves;

	@Column(precision = 5, scale = 2)
	private BigDecimal xg;

	@Column(precision = 5, scale = 2)
	private BigDecimal xa;

	/** API-Football 선수 ID (V6, 라인업 매핑으로 찾은 짝). 짝이 없으면 null */
	@Column(name = "apifootball_id")
	private Integer apifootballId;

	protected Player() {
	}

	public Integer getPlayerId() {
		return playerId;
	}

	public Integer getTeamId() {
		return teamId;
	}

	public String getWebName() {
		return webName;
	}

	public String getPosition() {
		return position;
	}

	public String getStatus() {
		return status;
	}

	public String getNews() {
		return news;
	}

	public Instant getNewsAddedAt() {
		return newsAddedAt;
	}

	public Short getChanceOfPlayingNext() {
		return chanceOfPlayingNext;
	}

	public Integer getMinutes() {
		return minutes;
	}

	public Short getStarts() {
		return starts;
	}

	public Short getGoals() {
		return goals;
	}

	public Short getAssists() {
		return assists;
	}

	public Short getCleanSheets() {
		return cleanSheets;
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

	public BigDecimal getXg() {
		return xg;
	}

	public BigDecimal getXa() {
		return xa;
	}

	public Integer getApifootballId() {
		return apifootballId;
	}

}
