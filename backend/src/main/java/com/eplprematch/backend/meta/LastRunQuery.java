package com.eplprematch.backend.meta;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * 소스(수집 함수)별 마지막 실행 상태. 한 수집 함수가 원본을 여러 종류 만들면(collect-fpl: fpl-bootstrap·fpl-fixtures,
 * collect-football-data: matches·standings) 적재도 원본 종류마다 따로 돌므로, 원본 종류별 마지막 실행 중 가장 나쁜 상태를
 * 돌려준다. 원본 종류는 details.key(V7, raw/{원본 종류}/...)에서 읽는다.
 *
 * details가 없는 예전 행(V7 전)은 원본 종류를 모른다. 그런 행은 같은 소스의 원본 종류가 있는 실행보다 나중일 때만 센다 (V7 뒤
 * 실행이 생기면 그보다 오래된 예전 실패가 계속 보이지 않게).
 */
@Repository
class LastRunQuery {

	// 나쁜 순서. 모르는 값은 failed와 같이 본다
	private static final List<String> SEVERITY = List.of("success", "partial", "failed");

	private static final String SQL = """
			SELECT DISTINCT ON (source, kind) source, kind, status, finished_at
			FROM (SELECT source, NULLIF(split_part(details ->> 'key', '/', 2), '') AS kind, status, finished_at, run_id
			      FROM collection_runs WHERE finished_at IS NOT NULL) r
			ORDER BY source, kind, finished_at DESC, run_id DESC
			""";

	private final JdbcTemplate jdbc;

	LastRunQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** 소스 → 마지막 상태. 끝난 실행이 없는 소스는 없다 */
	Map<String, LastRun> bySource() {
		Map<String, List<KindRun>> bySource = new LinkedHashMap<>();
		jdbc.query(SQL, (rs) -> {
			bySource.computeIfAbsent(rs.getString("source"), (s) -> new ArrayList<>())
				.add(new KindRun(rs.getString("kind"), rs.getString("status"),
						rs.getObject("finished_at", OffsetDateTime.class).toInstant()));
		});
		Map<String, LastRun> result = new LinkedHashMap<>();
		bySource.forEach((source, kinds) -> result.put(source, combine(kinds)));
		return result;
	}

	static LastRun combine(List<KindRun> kinds) {
		Instant latestKnownKind = kinds.stream()
			.filter((k) -> k.kind() != null)
			.map(KindRun::finishedAt)
			.max(Comparator.naturalOrder())
			.orElse(null);
		String worst = kinds.stream()
			.filter((k) -> k.kind() != null || latestKnownKind == null || k.finishedAt().isAfter(latestKnownKind))
			.map(KindRun::status)
			.max(Comparator.comparingInt(LastRunQuery::severity))
			.orElseThrow();
		Instant lastRunAt = kinds.stream().map(KindRun::finishedAt).max(Comparator.naturalOrder()).orElseThrow();
		return new LastRun(worst, lastRunAt);
	}

	private static int severity(String status) {
		int i = SEVERITY.indexOf(Objects.requireNonNullElse(status, "failed"));
		return (i >= 0) ? i : SEVERITY.indexOf("failed");
	}

	record KindRun(String kind, String status, Instant finishedAt) {

	}

	/** status = 원본 종류별 마지막 실행 중 가장 나쁜 상태, finishedAt = 마지막으로 끝난 실행의 종료 시각 */
	record LastRun(String status, Instant finishedAt) {

	}

}
