package com.eplprematch.backend;

import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.notNullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

// /api/meta/freshness의 lastStatus: 한 수집 함수가 원본을 여러 종류 만들면 원본 종류별 마지막 실행 중 가장 나쁜 상태.
// 행은 이 테스트 소스(test-*)만 넣고 끝나면 지운다 (ListApiTests의 dev-seed 소스 목록을 건드리지 않게)
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(statements = """
		INSERT INTO collection_runs (source, started_at, finished_at, status, item_count, details) VALUES
		  ('test-fpl', '2026-11-05T10:00:00Z', '2026-11-05T10:00:05Z', 'failed', 0,
		   '{"key": "raw/fpl-bootstrap/2026-11-05/1000.json"}'),
		  ('test-fpl', '2026-11-05T10:00:00Z', '2026-11-05T10:00:09Z', 'success', 380,
		   '{"key": "raw/fpl-fixtures/2026-11-05/1000.json"}'),
		  ('test-fd', '2026-11-05T09:00:00Z', '2026-11-05T09:00:05Z', 'failed', 0,
		   '{"key": "raw/football-data-matches/2026-11-05/0900.json"}'),
		  ('test-fd', '2026-11-05T10:00:00Z', '2026-11-05T10:00:05Z', 'success', 380,
		   '{"key": "raw/football-data-matches/2026-11-05/1000.json"}'),
		  ('test-fd', '2026-11-05T10:00:00Z', '2026-11-05T10:00:07Z', 'partial', 19,
		   '{"key": "raw/football-data-standings/2026-11-05/1000.json"}'),
		  ('test-old', '2026-11-04T09:00:00Z', '2026-11-04T09:00:05Z', 'failed', 0, NULL),
		  ('test-old', '2026-11-05T10:00:00Z', '2026-11-05T10:00:05Z', 'success', 5,
		   '{"key": "raw/api-football-fixtures/2026-11-05/1000.json"}'),
		  ('test-legacy', '2026-11-04T09:00:00Z', '2026-11-04T09:00:05Z', 'success', 5, NULL),
		  ('test-legacy', '2026-11-04T10:00:00Z', '2026-11-04T10:00:05Z', 'failed', 0, NULL);
		""")
@Sql(statements = "DELETE FROM collection_runs WHERE source LIKE 'test-%'",
		executionPhase = Sql.ExecutionPhase.AFTER_TEST_METHOD)
class FreshnessLastStatusTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@Test
	void lastStatusIsTheWorstLatestRunPerRawSourceKind() throws Exception {
		mvc.perform(get("/api/meta/freshness"))
			.andExpect(status().isOk())
			// fpl-bootstrap 적재가 실패하고 그 뒤 fpl-fixtures 적재가 성공해도 failed가 보인다. lastRunAt은 마지막 실행
			.andExpect(jsonPath("$.items[?(@.source == 'test-fpl')].lastStatus").value("failed"))
			.andExpect(jsonPath("$.items[?(@.source == 'test-fpl')].lastRunAt").value("2026-11-05T10:00:09Z"))
			// 같은 원본 종류는 마지막 실행만 본다: matches는 실패 뒤 성공, standings는 partial → partial
			.andExpect(jsonPath("$.items[?(@.source == 'test-fd')].lastStatus").value("partial"))
			// 원본 종류를 모르는 예전 행(V7 전 details NULL)은 그 뒤에 원본 종류가 있는 실행이 있으면 세지 않는다
			.andExpect(jsonPath("$.items[?(@.source == 'test-old')].lastStatus").value("success"))
			// 예전 행만 있으면 지금처럼 마지막 실행의 상태
			.andExpect(jsonPath("$.items[?(@.source == 'test-legacy')].lastStatus").value("failed"))
			.andExpect(jsonPath("$.items[?(@.source == 'test-legacy')].lastSuccessAt").value("2026-11-04T09:00:05Z"));
	}

	@Test
	@Transactional
	void modelBatchIsListedButLeftOutOfTheOldest() throws Exception {
		// 9-a: 팀원 모델 결과(model-batch)가 가장 오래돼도 oldestSuccessAt은 다른 소스 중 가장 오래된 값
		jdbc.update("""
				INSERT INTO collection_runs (source, started_at, finished_at, status, item_count, details) VALUES
				  ('model-batch', '2020-01-01T00:00:00Z', '2020-01-01T00:00:05Z', 'success', 3,
				   '{"key": "raw/model-predictions/2020-01-01/0000.csv", "skippedBy": {}}')
				""");
		mvc.perform(get("/api/meta/freshness"))
			.andExpect(jsonPath("$.items[?(@.source == 'model-batch')].lastSuccessAt").value("2020-01-01T00:00:05Z"))
			.andExpect(jsonPath("$.oldestSuccessAt").value(not("2020-01-01T00:00:05Z")))
			.andExpect(jsonPath("$.oldestSuccessAt").value(notNullValue()));
	}

}
