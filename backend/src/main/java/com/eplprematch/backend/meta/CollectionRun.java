package com.eplprematch.backend.meta;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

// 조회 전용. 행은 수집 Lambda가 쓴다 (run_id는 DB가 만든다)
@Entity
@Table(name = "collection_runs")
public class CollectionRun {

	@Id
	@Column(name = "run_id")
	private Long runId;

	@Column(nullable = false, length = 30)
	private String source;

	@Column(name = "finished_at")
	private Instant finishedAt;

	@Column(nullable = false, length = 10)
	private String status;

	protected CollectionRun() {
	}

	public Long getRunId() {
		return runId;
	}

	public String getSource() {
		return source;
	}

	public Instant getFinishedAt() {
		return finishedAt;
	}

	public String getStatus() {
		return status;
	}

}
