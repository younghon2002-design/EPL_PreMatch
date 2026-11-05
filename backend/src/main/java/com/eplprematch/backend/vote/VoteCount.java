package com.eplprematch.backend.vote;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 경기별 팬 투표 집계. 읽기 전용으로 쓰고, 증가는 VoteRepository의 upsert 한 문장으로만 한다.
 */
@Entity
@Table(name = "vote_counts")
public class VoteCount {

	@Id
	@Column(name = "match_id")
	private Integer matchId;

	@Column(nullable = false)
	private Integer home;

	@Column(nullable = false)
	private Integer draw;

	@Column(nullable = false)
	private Integer away;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	protected VoteCount() {
	}

	public Integer getMatchId() {
		return matchId;
	}

	public Integer getHome() {
		return home;
	}

	public Integer getDraw() {
		return draw;
	}

	public Integer getAway() {
		return away;
	}

	public Instant getUpdatedAt() {
		return updatedAt;
	}

}
