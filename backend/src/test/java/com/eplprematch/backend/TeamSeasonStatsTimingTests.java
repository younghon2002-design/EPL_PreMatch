package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Arrays;

import org.junit.jupiter.api.Test;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.jdbc.Sql;

import com.eplprematch.backend.team.SeasonStatsService;
import com.eplprematch.backend.team.SeasonStatsViews.SeasonStats;

/**
 * 팀 시즌 기록을 캐시 없이 요청마다 계산할 때 걸리는 시간 (한 시즌 크기 가짜 데이터, team-season-timing-seed.sql). 숫자는 로그로 남기고
 * 크게 잡은 상한만 본다. TeamSeasonStatsApiTests와 같은 컨텍스트(시즌 2030)를 쓰고, 시즌 2031을 서비스에 직접 넘긴다.
 */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused", "app.season=2030" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/team-season-timing-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class TeamSeasonStatsTimingTests {

	private static final Logger log = LoggerFactory.getLogger(TeamSeasonStatsTimingTests.class);

	private static final short SEASON = 2031;

	private static final int WARM_UP = 3;

	private static final int RUNS = 20;

	@Autowired
	private SeasonStatsService service;

	@Test
	void aFullSeasonIsComputedPerRequest() {
		for (int i = 0; i < WARM_UP; i++) {
			service.forTeam(57, SEASON);
		}
		long[] micros = new long[RUNS];
		SeasonStats last = null;
		for (int i = 0; i < RUNS; i++) {
			long start = System.nanoTime();
			last = service.forTeam(57, SEASON).orElseThrow();
			micros[i] = (System.nanoTime() - start) / 1_000;
		}
		Arrays.sort(micros);
		double medianMs = micros[RUNS / 2] / 1000.0;
		double maxMs = micros[RUNS - 1] / 1000.0;
		log.info("team season stats, 380 matches + 10,640 rating rows: median {} ms, max {} ms ({} runs)", medianMs,
				maxMs, RUNS);
		System.out.printf("TEAM_SEASON_STATS_TIMING median=%.1fms max=%.1fms runs=%d%n", medianMs, maxMs, RUNS);

		assertThat(last.record().played()).isEqualTo(38);
		assertThat(last.metrics().shots().matches()).isEqualTo(38);
		assertThat(last.metrics().shots().rank()).isNotNull();
		assertThat(last.rating().ratedMatches()).isEqualTo(38);
		assertThat(last.rating().top()).hasSize(3);
		assertThat(maxMs).isLessThan(2000);
	}

}
