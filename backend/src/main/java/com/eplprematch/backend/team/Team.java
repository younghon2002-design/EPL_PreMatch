package com.eplprematch.backend.team;

import java.time.Instant;
import java.util.List;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "teams")
public class Team {

	@Id
	@Column(name = "team_id")
	private Integer teamId;

	@Column(nullable = false, length = 100)
	private String name;

	@Column(name = "short_name", length = 50)
	private String shortName;

	@JdbcTypeCode(SqlTypes.CHAR)
	@Column(length = 3)
	private String tla;

	@Column(name = "name_ko", nullable = false, length = 50)
	private String nameKo;

	@Column(name = "crest_url")
	private String crestUrl;

	@Column(name = "fpl_code", unique = true)
	private Integer fplCode;

	@Column(name = "fpl_id", unique = true)
	private Short fplId;

	@Column(name = "clubelo_name", unique = true, length = 50)
	private String clubeloName;

	@Column(name = "apifootball_id", unique = true)
	private Integer apifootballId;

	@JdbcTypeCode(SqlTypes.ARRAY)
	private List<String> aliases;

	@Column(nullable = false)
	private boolean active;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	protected Team() {
	}

	public Integer getTeamId() {
		return teamId;
	}

	public String getName() {
		return name;
	}

	public String getShortName() {
		return shortName;
	}

	public String getTla() {
		return tla;
	}

	public String getNameKo() {
		return nameKo;
	}

	public String getCrestUrl() {
		return crestUrl;
	}

	public Integer getFplCode() {
		return fplCode;
	}

	public Short getFplId() {
		return fplId;
	}

	public String getClubeloName() {
		return clubeloName;
	}

	public Integer getApifootballId() {
		return apifootballId;
	}

	public List<String> getAliases() {
		return aliases;
	}

	public boolean isActive() {
		return active;
	}

	public Instant getUpdatedAt() {
		return updatedAt;
	}

}
