package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.containsString;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

// POST /api/news/{id}/click (V10 click_count, 11-27). dev-seed의 기사(커밋된 행)를 눌러 증가분을 본다.
// 제한은 IP(X-Forwarded-For 마지막 값)마다라 테스트마다 다른 주소를 쓴다(컨트롤러의 메모리 제한은 컨텍스트에서 하나다)
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class NewsClickApiTests {

	private static final String REVIEW_URL = "https://example.com/dev/arsenal-brighton-review";

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private String articleId() {
		return jdbc.queryForObject("SELECT article_id FROM news_articles WHERE url = ?", String.class, REVIEW_URL).trim();
	}

	private int clicks() {
		return jdbc.queryForObject("SELECT click_count FROM news_articles WHERE url = ?", Integer.class, REVIEW_URL);
	}

	private ResultActions click(String id, String ip) throws Exception {
		return mvc.perform(post("/api/news/" + id + "/click").header("X-Forwarded-For", "198.51.100.200, " + ip));
	}

	@Test
	void aClickAddsOneAndAnswersNoContent() throws Exception {
		int before = clicks();
		click(articleId(), "203.0.113.1").andExpect(status().isNoContent()).andExpect(content().string(""));
		assertThat(clicks()).isEqualTo(before + 1);
	}

	@Test
	void sameSiteOriginIsFineAndNoOriginIsFine() throws Exception {
		int before = clicks();
		mvc.perform(post("/api/news/" + articleId() + "/click").header("Origin", "http://localhost")
			.header("X-Forwarded-For", "203.0.113.2")).andExpect(status().isNoContent());
		click(articleId(), "203.0.113.2").andExpect(status().isNoContent());
		assertThat(clicks()).isEqualTo(before + 2);
	}

	@Test
	void anotherSitesOriginIsForbidden() throws Exception {
		int before = clicks();
		for (String origin : List.of("http://evil.example", "null", "http://localhost:5173", "https://localhost.evil.example")) {
			mvc.perform(post("/api/news/" + articleId() + "/click").header("Origin", origin)
				.header("X-Forwarded-For", "203.0.113.3")).andExpect(status().isForbidden());
		}
		assertThat(clicks()).isEqualTo(before);
	}

	@Test
	void unknownIdIsNotFoundAndMalformedIdIsBadRequest() throws Exception {
		click("0".repeat(64), "203.0.113.4").andExpect(status().isNotFound());
		click("abc", "203.0.113.4").andExpect(status().isBadRequest());
		click(articleId().toUpperCase(), "203.0.113.4").andExpect(status().isBadRequest());
		click("g".repeat(64), "203.0.113.4").andExpect(status().isBadRequest());
	}

	@Test
	void moreThanThirtyClicksAMinuteFromOneAddressAreTooMany() throws Exception {
		// 1분 고정 창: 61번이면 창이 둘로 갈려도 한 창은 30번을 넘는다(테스트가 1분 안에 끝나는 한)
		int before = clicks();
		int ok = 0;
		int tooMany = 0;
		for (int i = 0; i < 61; i++) {
			int code = click(articleId(), "203.0.113.5").andReturn().getResponse().getStatus();
			if (code == 204) {
				ok++;
			}
			else if (code == 429) {
				tooMany++;
			}
		}
		assertThat(ok + tooMany).isEqualTo(61);
		assertThat(tooMany).isGreaterThanOrEqualTo(1);
		assertThat(ok).isLessThanOrEqualTo(60);
		assertThat(clicks()).isEqualTo(before + ok);
		// 다른 주소는 따로 센다, 응답에 주소를 싣지 않는다
		click(articleId(), "203.0.113.6").andExpect(status().isNoContent());
		for (int i = 0; i < 31; i++) {
			click(articleId(), "203.0.113.7");
		}
		click(articleId(), "203.0.113.7").andExpect(status().isTooManyRequests())
			.andExpect(content().string(not(containsString("203.0.113"))));
	}

	@Test
	void clicksAtTheSameMomentAreAllCounted() throws Exception {
		// 읽고 쓰지 않는 한 문장 UPDATE라 동시에 눌러도 빠지지 않는다: 10개 스레드 × 20번 = 200
		int before = clicks();
		String id = articleId();
		int threads = 10;
		int each = 20;
		CyclicBarrier together = new CyclicBarrier(threads);
		ExecutorService pool = Executors.newFixedThreadPool(threads);
		try {
			List<Future<Integer>> runs = new ArrayList<>();
			for (int t = 0; t < threads; t++) {
				String ip = "192.0.2." + (10 + t);
				runs.add(pool.submit(() -> {
					together.await(30, TimeUnit.SECONDS);
					int done = 0;
					for (int i = 0; i < each; i++) {
						done += (click(id, ip).andReturn().getResponse().getStatus() == 204) ? 1 : 0;
					}
					return done;
				}));
			}
			int done = 0;
			for (Future<Integer> run : runs) {
				done += run.get(60, TimeUnit.SECONDS);
			}
			assertThat(done).isEqualTo(threads * each);
		}
		finally {
			pool.shutdownNow();
		}
		assertThat(clicks()).isEqualTo(before + threads * each);
	}

}
