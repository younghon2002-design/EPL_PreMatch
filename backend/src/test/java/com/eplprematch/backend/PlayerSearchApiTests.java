package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

// 선수 검색 GET /api/players/search (12-09). 데이터는 dev-seed.sql + player-search-seed.sql(끝나면 지운다)
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = { "/dev-seed.sql", "/player-search-seed.sql" }, executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
@Sql(scripts = "/player-search-cleanup.sql", executionPhase = Sql.ExecutionPhase.AFTER_TEST_CLASS)
@ExtendWith(OutputCaptureExtension.class)
class PlayerSearchApiTests {

	@Autowired
	private MockMvc mvc;

	private ResultActions search(String q) throws Exception {
		return mvc.perform(get("/api/players/search").param("q", q));
	}

	/** expected가 없으면 빈 목록 */
	private ResultActions ids(String q, Integer... expected) throws Exception {
		ResultActions result = search(q).andExpect(status().isOk());
		return (expected.length == 0) ? result.andExpect(jsonPath("$.items", hasSize(0)))
				: result.andExpect(jsonPath("$.items[*].id", contains(expected)));
	}

	@Test
	void koreanPartialMatchRanksExactThenPrefixThenMiddle() throws Exception {
		// 부카요 사카(정확, 1500분) → 사카모토(앞부분, 2000분) → 이사카(중간, 5000분). 등급이 출전 시간보다 먼저다
		ids("사카", 99801, 99802, 99803);
		ids("부카요", 99801);
		ids("카요", 99801);
		ids("외데고르", 99806);
	}

	@Test
	void englishIgnoresCase() throws Exception {
		ids("saka", 99801, 99802, 99803);
		ids("SAKA", 99801, 99802, 99803);
		ids("Bukayo", 99801);
		ids("VIRGIL", 99810);
	}

	@Test
	void spacesAndSeparatorsAreIgnored() throws Exception {
		ids("반다이크", 99810);
		ids("반 다이크", 99810);
		ids("van dijk", 99810);
		ids("vandijk", 99810);
		ids("부카요사카", 99801);
		ids("b.fernandes", 99811);
		ids("bruno fernandes", 99811);
		ids("fernandes", 99811);
	}

	@Test
	void accentsAreIgnoredBothWays() throws Exception {
		ids("odegaard", 99806);
		ids("Ødegaard", 99806);
		ids("gyokeres", 99807);
		ids("Gyökeres", 99807);
		ids("dordevic", 99808);
		ids("weissmann", 99809);
		ids("weißmann", 99809);
	}

	@Test
	void sameTierOrdersByMinutesThenWebNameThenId() throws Exception {
		// 모두 앞부분 일치. 1000분 → 900분 2명(이름순) → 800분 같은 이름 2명(id순) → 700 → 600 → 500. 8명에서 끊는다
		ids("qx", 99825, 99822, 99821, 99823, 99824, 99826, 99827, 99828);
	}

	@Test
	void returnsAtMostEight() throws Exception {
		search("qx").andExpect(jsonPath("$.items", hasSize(8)));
		// 'a'는 dev-seed와 검색 시드 선수 여럿에 걸린다
		search("a").andExpect(jsonPath("$.items", hasSize(8)));
	}

	@Test
	void leavesOutPlayersWhoLeftTheLeague() throws Exception {
		// u(사카이)·n(사카타)는 빠지고, d·i·s와 status NULL은 남는다
		ids("사카이");
		ids("sakata");
		ids("sakai");
		ids("gyokeres", 99807);
		ids("dordevic", 99808);
		ids("weissmann", 99809);
		ids("nullstat", 99812);
		// dev-seed의 Fontaine(u)·Kerr(n)도 빠진다
		ids("fontaine");
		ids("kerr");
	}

	@Test
	void responseShape() throws Exception {
		search("saka").andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
			.andExpect(jsonPath("$.items[0].id").value(99801))
			.andExpect(jsonPath("$.items[0].webName").value("Saka"))
			.andExpect(jsonPath("$.items[0].nameKo").value("부카요 사카"))
			.andExpect(jsonPath("$.items[0].position").value("MID"))
			.andExpect(jsonPath("$.items[0].team.id").value(57))
			.andExpect(jsonPath("$.items[0].team.tla").value("ARS"))
			.andExpect(jsonPath("$.items[0].team.nameKo").value("아스널"))
			.andExpect(jsonPath("$.items[0].photoUrl").value("https://media.api-sports.io/football/players/1460.png"))
			.andExpect(jsonPath("$.items[1].photoUrl").value(nullValue()));
		// 한글 이름이 없으면 필드를 빼지 않고 null
		search("dordevic").andExpect(jsonPath("$.items[0].nameKo").value(nullValue()))
			.andExpect(jsonPath("$.items[0].webName").value("Đorđević"));
	}

	@Test
	void searchPathDoesNotShadowPlayerPage() throws Exception {
		mvc.perform(get("/api/players/99001")).andExpect(status().isOk())
			.andExpect(jsonPath("$.player.webName").value("Holt"));
	}

	@Test
	void badQueriesAre400() throws Exception {
		mvc.perform(get("/api/players/search")).andExpect(status().isBadRequest())
			.andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON));
		search("").andExpect(status().isBadRequest());
		search("   ").andExpect(status().isBadRequest());
		search(" .-' ").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("q must contain a letter or digit"));
		search("가".repeat(51)).andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("q must be 1 to 50 characters (got 51)"));
		// 앞뒤 공백은 세지 않는다. 50자는 받는다(맞는 선수 없음)
		ids("  " + "가".repeat(50) + "  ");
		// 한 글자도 받는다
		search("사").andExpect(status().isOk());
	}

	@Test
	void queryTextIsNotLoggedOrEchoed(CapturedOutput output) throws Exception {
		String marker = "zqxsearchmarker";
		ids(marker);
		search(marker + "a".repeat(40)).andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail", not(containsString(marker))))
			.andExpect(jsonPath("$.instance", not(containsString(marker))));
		search(marker + " ").andExpect(status().isOk());
		assertThat(output.getAll()).doesNotContain(marker);
	}

}
