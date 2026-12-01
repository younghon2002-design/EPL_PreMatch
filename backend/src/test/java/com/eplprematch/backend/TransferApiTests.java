package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasSize;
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

/** 12-1 위키백과 이적(V15): 선수 페이지 transfers, 팀 상세 transfers. 데이터는 dev-seed.sql 끝의 이적 INSERT */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class TransferApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	@Test
	void playerPageListsTransfersNewestFirst() throws Exception {
		call("/api/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.transfers", hasSize(2)))
			.andExpect(jsonPath("$.transfers[*].window", contains("2026-06", "2026-01")))
			.andExpect(jsonPath("$.transfers[0].date").value("2026-07-01"))
			.andExpect(jsonPath("$.transfers[0].type").value("transfer"))
			// 우리 팀이 아니면 team null, 위키 표기 원문은 name
			.andExpect(jsonPath("$.transfers[0].from.team").value(nullValue()))
			.andExpect(jsonPath("$.transfers[0].from.name").value("Example Town"))
			.andExpect(jsonPath("$.transfers[0].to.team.id").value(57))
			.andExpect(jsonPath("$.transfers[0].to.team.nameKo").value("아스널"))
			.andExpect(jsonPath("$.transfers[0].fee").value("£20m"))
			.andExpect(jsonPath("$.transfers[0].feeType").value("amount"))
			.andExpect(jsonPath("$.transfers[0].loanEndDate").value(nullValue()))
			.andExpect(jsonPath("$.transfers[0].sourceUrl")
				.value("https://en.wikipedia.org/w/index.php?title=Example&oldid=1"));
	}

	@Test
	void loanHasEndDateAndNoFee() throws Exception {
		call("/api/players/99211").andExpect(status().isOk())
			.andExpect(jsonPath("$.transfers", hasSize(1)))
			.andExpect(jsonPath("$.transfers[0].type").value("loan"))
			.andExpect(jsonPath("$.transfers[0].from.team.id").value(64))
			.andExpect(jsonPath("$.transfers[0].to.team.id").value(66))
			.andExpect(jsonPath("$.transfers[0].loanEndDate").value("2027-06-30"))
			.andExpect(jsonPath("$.transfers[0].fee").value(nullValue()))
			.andExpect(jsonPath("$.transfers[0].feeType").value(nullValue()));
	}

	@Test
	void playerWithoutTransfersGetsAnEmptyList() throws Exception {
		call("/api/players/99001").andExpect(status().isOk()).andExpect(jsonPath("$.transfers", hasSize(0)));
	}

	@Test
	void teamDetailShowsTheLatestWindowInAndOut() throws Exception {
		call("/api/teams/57").andExpect(status().isOk())
			.andExpect(jsonPath("$.transfers.window").value("2026-06"))
			.andExpect(jsonPath("$.transfers.in", hasSize(1)))
			.andExpect(jsonPath("$.transfers.in[0].player.id").value(99013))
			.andExpect(jsonPath("$.transfers.in[0].player.nameKo").value("애덤스"))
			.andExpect(jsonPath("$.transfers.in[0].player.photoUrl")
				.value("https://media.api-sports.io/football/players/910013.png"))
			.andExpect(jsonPath("$.transfers.in[0].playerName").value("Tom Adams"))
			// 상대 팀: 들어온 선수면 보낸 팀
			.andExpect(jsonPath("$.transfers.in[0].team.name").value("Example Town"))
			.andExpect(jsonPath("$.transfers.in[0].team.team").value(nullValue()))
			// 짝이 없는 선수는 player null, 이름 원문만. 지워진 행(Gone Player)은 나오지 않는다
			.andExpect(jsonPath("$.transfers.out", hasSize(1)))
			.andExpect(jsonPath("$.transfers.out[0].player").value(nullValue()))
			.andExpect(jsonPath("$.transfers.out[0].playerName").value("Youth Player"))
			.andExpect(jsonPath("$.transfers.out[0].team.name").value("Example Rovers"))
			.andExpect(jsonPath("$.transfers.out[0].feeType").value("free"));
	}

	@Test
	void teamWithNoRowsInTheLatestWindowGetsEmptyLists() throws Exception {
		call("/api/teams/397").andExpect(status().isOk())
			.andExpect(jsonPath("$.transfers.window").value("2026-06"))
			.andExpect(jsonPath("$.transfers.in", hasSize(0)))
			.andExpect(jsonPath("$.transfers.out", hasSize(0)));
		// 맨유: 리버풀에서 임대로 들어온 Moss
		call("/api/teams/66").andExpect(status().isOk())
			.andExpect(jsonPath("$.transfers.in[0].type").value("loan"))
			.andExpect(jsonPath("$.transfers.in[0].team.team.id").value(64));
	}

	@Test
	@Transactional
	void noLoadedTransfersAtAllMeansNull() throws Exception {
		jdbc.update("UPDATE transfers SET removed_at = now()");
		call("/api/teams/57").andExpect(status().isOk()).andExpect(jsonPath("$.transfers").value(nullValue()));
		call("/api/players/99013").andExpect(status().isOk()).andExpect(jsonPath("$.transfers", hasSize(0)));
	}

}
