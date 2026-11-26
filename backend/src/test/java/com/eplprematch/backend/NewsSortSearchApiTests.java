package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsInAnyOrder;
import static org.hamcrest.Matchers.hasSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

// GET /api/news?sort=latest|views&q= (11-27). 테스트마다 기사를 넣고 되돌린다(@Transactional, 요청도 같은 트랜잭션).
// 발행 시각은 DB now() 기준 상대값이라 views의 7일 경계가 실행 시각과 상관없다. dev-seed 기사는 11월 초라 views에 안 나온다
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
@Transactional
class NewsSortSearchApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	/** 검색어는 param으로 넘긴다 (URL 문자열에 %25 등을 넣으면 MockMvc가 다시 인코딩한다) */
	private ResultActions search(String q, String... more) throws Exception {
		var request = get("/api/news").param("q", q);
		for (int i = 0; i + 1 < more.length; i += 2) {
			request = request.param(more[i], more[i + 1]);
		}
		return mvc.perform(request);
	}

	/** published: now()에 더할 간격(예: "-3 days") */
	private void add(String slug, String title, String teams, String published, int clicks) {
		add(slug, title, null, null, teams, published, clicks);
	}

	private void add(String slug, String title, String titleKo, String summaryKo, String teams, String published,
			int clicks) {
		String url = "https://example.com/test/" + slug;
		jdbc.update("""
				INSERT INTO news_articles (article_id, source, team_ids, title, title_ko, summary_ko, url, published_at,
				                           click_count)
				VALUES (encode(sha256(convert_to(?, 'UTF8')), 'hex'), 'bbc', CAST(? AS integer[]), ?, ?, ?, ?,
				        now() + CAST(? AS interval), ?)
				""", url, teams, title, titleKo, summaryKo, url, published, clicks);
	}

	private String idOf(String slug) {
		return jdbc.queryForObject("SELECT article_id FROM news_articles WHERE url = ?", String.class,
				"https://example.com/test/" + slug).trim();
	}

	// sort

	@Test
	void viewsAreTheLastSevenDaysMostClickedFirst() throws Exception {
		add("a", "A", "{57}", "-1 days", 5);
		add("b", "B", "{57}", "-2 days", 9);
		add("c", "C", "{57}", "-3 days", 5);              // A와 조회 수가 같고 더 오래됐다 → A 다음
		add("d", "D", "{}", "-6 days -23 hours", 1);     // 7일 안
		add("e", "E", "{57}", "-7 days -1 minutes", 100); // 7일 밖: 조회 수가 커도 빠진다
		call("/api/news?sort=views").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].title", contains("B", "A", "C", "D")))
			.andExpect(jsonPath("$.items[0].clickCount").value(9))
			.andExpect(jsonPath("$.hasNext").value(false));
		// latest는 기간 제한 없이 그대로 (E도, dev-seed도 나온다)
		call("/api/news?size=50").andExpect(jsonPath("$.items", hasSize(11)))
			.andExpect(jsonPath("$.items[0].title").value("A"));
	}

	@Test
	void sameClicksAndSameTimeGoByArticleId() throws Exception {
		jdbc.update("SET LOCAL TIME ZONE 'UTC'");
		add("same-1", "S1", "{57}", "-4 days", 2);
		add("same-2", "S2", "{57}", "-4 days", 2);   // 같은 트랜잭션의 now()라 발행 시각도 같다
		List<String> ids = List.of(idOf("same-1"), idOf("same-2"));
		String first = (ids.get(0).compareTo(ids.get(1)) < 0) ? "S1" : "S2";
		String second = first.equals("S1") ? "S2" : "S1";
		call("/api/news?sort=views").andExpect(jsonPath("$.items[*].title", contains(first, second)));
	}

	@Test
	void viewsWorkWithTeamAndPaging() throws Exception {
		add("t1", "T1", "{397}", "-1 days", 3);
		add("t2", "T2", "{397,57}", "-1 days", 7);
		add("t3", "T3", "{397}", "-2 days", 1);
		add("other", "Other", "{64}", "-1 days", 50);
		call("/api/news?sort=views&team=397&size=2").andExpect(jsonPath("$.items[*].title", contains("T2", "T1")))
			.andExpect(jsonPath("$.hasNext").value(true));
		call("/api/news?sort=views&team=397&size=2&page=1").andExpect(jsonPath("$.items[*].title", contains("T3")))
			.andExpect(jsonPath("$.hasNext").value(false));
	}

	@Test
	void sortMustBeLatestOrViews() throws Exception {
		call("/api/news?sort=popular").andExpect(status().isBadRequest());
		call("/api/news?sort=VIEWS").andExpect(status().isBadRequest());
		call("/api/news?sort=latest").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[0].title").value("Premier League power rankings: week 10"))
			.andExpect(jsonPath("$.items[0].clickCount").value(0));
	}

	// q

	@Test
	void searchFindsTitleKoreanTitleAndKoreanSummaryIgnoringCase() throws Exception {
		// dev-seed: 영어 제목에 Arsenal 2건, 한국어 제목 '아스널' 1건, 한국어 요약 '햄스트링' 1건
		search("ARSENAL").andExpect(jsonPath("$.items[*].title",
				containsInAnyOrder("Arsenal edge Brighton in late thriller", "Inside Arsenal's pressing structure")));
		search("아스널").andExpect(jsonPath("$.items[*].title",
				contains("Arsenal edge Brighton in late thriller")));
		search("햄스트링").andExpect(jsonPath("$.items[*].title", contains("Moreau faces three weeks out")));
		search("nothing-like-this").andExpect(jsonPath("$.items", hasSize(0)));
		// 원문 요약(summary_src)은 찾지 않는다(응답에 없는 글)
		search("stoppage-time").andExpect(jsonPath("$.items", hasSize(0)));
	}

	@Test
	void percentUnderscoreAndBackslashAreSearchedLiterally() throws Exception {
		add("pct", "Fitness: 100% ready", "{57}", "-1 days", 0);
		add("plain", "Fitness: 1000 ready", "{57}", "-1 days", 0);
		add("under", "Tag a_b here", "{57}", "-1 days", 0);
		add("any", "Tag axb here", "{57}", "-1 days", 0);
		add("slash", "Path c\\d here", "{57}", "-1 days", 0);
		add("noslash", "Path cd here", "{57}", "-1 days", 0);
		search("0%").andExpect(jsonPath("$.items[*].title", contains("Fitness: 100% ready")));
		search("a_b").andExpect(jsonPath("$.items[*].title", contains("Tag a_b here")));
		search("c\\d").andExpect(jsonPath("$.items[*].title", contains("Path c\\d here")));
		search("%%").andExpect(jsonPath("$.items", hasSize(0)));
		search("__").andExpect(jsonPath("$.items", hasSize(0)));
	}

	@Test
	void searchLengthIsTwoToFiftyAfterTrimming() throws Exception {
		search("a").andExpect(status().isBadRequest());
		search("").andExpect(status().isBadRequest());
		search("   ").andExpect(status().isBadRequest());
		search(" a ").andExpect(status().isBadRequest());
		search("x".repeat(51)).andExpect(status().isBadRequest());
		search("x".repeat(50)).andExpect(status().isOk());
		search("  Moreau  ").andExpect(jsonPath("$.items", hasSize(1)));
		search("모로").andExpect(status().isOk()).andExpect(jsonPath("$.items", hasSize(1)));  // 한글 2자
	}

	@Test
	void searchWorksWithTeamAndViews() throws Exception {
		add("liv-1", "Liverpool press on", "{64}", "-1 days", 4);
		add("liv-2", "Liverpool rest stars", "{64}", "-2 days", 8);
		add("liv-old", "Liverpool archive", "{64}", "-9 days", 99);
		add("ars", "Liverpool and Arsenal", "{57}", "-1 days", 20);
		search("liverpool", "team", "64", "sort", "views")
			.andExpect(jsonPath("$.items[*].title", contains("Liverpool rest stars", "Liverpool press on")));
		search("liverpool", "team", "64").andExpect(jsonPath("$.items[*].title",
				contains("Liverpool press on", "Liverpool rest stars", "Liverpool archive",
						"Liverpool and Man City share the points")));
	}

}
