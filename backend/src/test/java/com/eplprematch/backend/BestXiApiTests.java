package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.nullValue;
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
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

/**
 * V17 베스트 11 API: /api/best-xi, /api/best-xi/rounds/{round}, /api/best-xi/selections. 데이터는 dev-seed.sql의 베스트 11
 * (2026 시즌 9·10라운드, 2025 시즌 38라운드)
 */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class BestXiApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	@Test
	void overviewListsThisSeasonRoundsAndTheLatestOne() throws Exception {
		call("/api/best-xi").andExpect(status().isOk())
			.andExpect(jsonPath("$.season").value(2026))
			.andExpect(jsonPath("$.basis").value("fpl-round-points"))
			.andExpect(jsonPath("$.rounds", contains(9, 10)))
			.andExpect(jsonPath("$.latest.round").value(10))
			.andExpect(jsonPath("$.latest.formation").value("3-5-2"))
			.andExpect(jsonPath("$.latest.players", hasSize(11)));
	}

	@Test
	void roundDetailHasFormationTotalTopPlayerAndElevenInSlotOrder() throws Exception {
		call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andExpect(jsonPath("$.season").value(2026))
			.andExpect(jsonPath("$.round").value(10))
			.andExpect(jsonPath("$.basis").value("fpl-round-points"))
			.andExpect(jsonPath("$.deadlineAt").value("2026-10-31T10:00:00Z"))
			.andExpect(jsonPath("$.formation").value("3-5-2"))
			.andExpect(jsonPath("$.totalPoints").value(110))
			.andExpect(jsonPath("$.players[*].slot", contains(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)))
			.andExpect(jsonPath("$.players[*].position",
					contains("GKP", "DEF", "DEF", "DEF", "MID", "MID", "MID", "MID", "MID", "FWD", "FWD")))
			.andExpect(jsonPath("$.players[9].id").value(99013))
			.andExpect(jsonPath("$.players[9].webName").value("Adams"))
			.andExpect(jsonPath("$.players[9].points").value(15))
			.andExpect(jsonPath("$.players[9].team.id").value(57))
			.andExpect(jsonPath("$.players[9].photoUrl")
				.value("https://media.api-sports.io/football/players/910013.png"))
			.andExpect(jsonPath("$.players[0].photoUrl").value(nullValue()))
			.andExpect(jsonPath("$.topPlayer.id").value(99013))
			.andExpect(jsonPath("$.topPlayer.points").value(15))
			.andExpect(jsonPath("$.topPlayer.position").value("FWD"))
			.andExpect(jsonPath("$.topPlayer.team.id").value(57));
	}

	@Test
	void positionAndTeamAreTheValuesWhenSelected() throws Exception {
		// Moss는 9라운드 때 리버풀(64) 소속으로 뽑혔고 지금은 맨유(66)다
		call("/api/best-xi/rounds/9").andExpect(status().isOk())
			.andExpect(jsonPath("$.formation").value("4-4-2"))
			.andExpect(jsonPath("$.totalPoints").value(97))
			.andExpect(jsonPath("$.players[10].id").value(99211))
			.andExpect(jsonPath("$.players[10].team.id").value(64));
	}

	@Test
	@Transactional
	void positionStaysTheOneWhenSelectedAfterThePlayerMoves() throws Exception {
		// Moss가 9라운드 FWD로 뽑힌 뒤 지금 포지션이 MID로 바뀌어도 상세·순위·필터는 선정 당시 포지션(FWD)을 쓴다
		jdbc.update("UPDATE players SET position = 'MID' WHERE player_id = 99211");
		call("/api/best-xi/rounds/9").andExpect(status().isOk())
			.andExpect(jsonPath("$.formation").value("4-4-2"))
			.andExpect(jsonPath("$.players[10].id").value(99211))
			.andExpect(jsonPath("$.players[10].position").value("FWD"));
		call("/api/best-xi/selections?position=fwd").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", contains("Adams", "Silva", "Moss")))
			.andExpect(jsonPath("$.items[2].position").value("FWD"));
		call("/api/best-xi/selections?position=mid").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", not(hasItem("Moss"))));
	}

	@Test
	@Transactional
	void aTopPlayerOutsideTheElevenUsesCurrentValues() throws Exception {
		jdbc.update("UPDATE best_xi_rounds SET top_player_id = 99211, top_points = 20 WHERE season = 2026 AND round = 10");
		call("/api/best-xi/rounds/10").andExpect(status().isOk())
			.andExpect(jsonPath("$.topPlayer.id").value(99211))
			.andExpect(jsonPath("$.topPlayer.points").value(20))
			.andExpect(jsonPath("$.topPlayer.position").value("FWD"))
			.andExpect(jsonPath("$.topPlayer.team.id").value(66));
	}

	@Test
	void badOrMissingRounds() throws Exception {
		call("/api/best-xi/rounds/0").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("round must be between 1 and 38"));
		call("/api/best-xi/rounds/39").andExpect(status().isBadRequest());
		call("/api/best-xi/rounds/abc").andExpect(status().isBadRequest());
		call("/api/best-xi/rounds/11").andExpect(status().isNotFound())
			.andExpect(jsonPath("$.detail").value("Best XI for round 11 not found"));
		// 지난 시즌(2025)의 38라운드는 이번 시즌 응답에 없다
		call("/api/best-xi/rounds/38").andExpect(status().isNotFound());
	}

	@Test
	@Transactional
	void noStoredRoundsIsAnEmptyOverview() throws Exception {
		jdbc.update("DELETE FROM best_xi_players WHERE season = 2026");
		jdbc.update("DELETE FROM best_xi_rounds WHERE season = 2026");
		call("/api/best-xi").andExpect(status().isOk())
			.andExpect(jsonPath("$.season").value(2026))
			.andExpect(jsonPath("$.basis").value("fpl-round-points"))
			.andExpect(jsonPath("$.rounds", hasSize(0)))
			.andExpect(jsonPath("$.latest").value(nullValue()));
		call("/api/best-xi/selections").andExpect(status().isOk()).andExpect(jsonPath("$.items", hasSize(0)));
	}

	@Test
	void selectionsRankByCountWithTies() throws Exception {
		// 2번: Adams(27점) → Baker·Carter(21점, 이름순) → Palmer(19) → Okafor(17) → Haddad(15), 모두 1위. 다음은 7위
		call("/api/best-xi/selections").andExpect(status().isOk())
			.andExpect(jsonPath("$.items", hasSize(16)))
			.andExpect(jsonPath("$.items[0:6].webName",
					contains("Adams", "Baker", "Carter", "Palmer", "Okafor", "Haddad")))
			.andExpect(jsonPath("$.items[0:7].rank", contains(1, 1, 1, 1, 1, 1, 7)))
			.andExpect(jsonPath("$.items[0].selections").value(2))
			.andExpect(jsonPath("$.items[0].points").value(27))
			.andExpect(jsonPath("$.items[0].lastRound").value(10))
			.andExpect(jsonPath("$.items[0].position").value("FWD"))
			.andExpect(jsonPath("$.items[0].photoUrl").value("https://media.api-sports.io/football/players/910013.png"))
			.andExpect(jsonPath("$.items[6].webName").value("Silva"));
	}

	@Test
	void selectionsFilterByPositionWhenSelected() throws Exception {
		call("/api/best-xi/selections?position=def").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", contains("Okafor", "Haddad", "Cole", "Price", "Walsh")))
			.andExpect(jsonPath("$.items[*].rank", contains(1, 1, 3, 3, 3)))
			.andExpect(jsonPath("$.items[*].position", contains("DEF", "DEF", "DEF", "DEF", "DEF")));
		// Moss: 선정 당시 팀(64)이 아니라 지금 소속(66). 이번 시즌 기록만 (2025 시즌 38라운드의 Adams는 세지 않는다)
		call("/api/best-xi/selections?position=fwd").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", contains("Adams", "Silva", "Moss")))
			.andExpect(jsonPath("$.items[*].rank", contains(1, 2, 2)))
			.andExpect(jsonPath("$.items[2].team.id").value(66));
	}

	@Test
	void selectionsLimitAndBadValues() throws Exception {
		call("/api/best-xi/selections?limit=2").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].webName", contains("Adams", "Baker")));
		call("/api/best-xi/selections?position=gk").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("position must be one of gkp, def, mid, fwd"));
		call("/api/best-xi/selections?position=DEF").andExpect(status().isBadRequest());
		call("/api/best-xi/selections?limit=0").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("limit must be between 1 and 50"));
		call("/api/best-xi/selections?limit=51").andExpect(status().isBadRequest());
	}

}
