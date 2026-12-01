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
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

/** 12-1 위키데이터 경력(V16): 선수 페이지 career. 데이터는 dev-seed.sql 끝의 경력 INSERT */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class CareerApiTests {

	@Autowired
	private MockMvc mvc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	@Test
	void careerIsYearLevelOldestFirstWithTheCurrentClubMarked() throws Exception {
		call("/api/players/99013").andExpect(status().isOk())
			// 지워진 문장(Removed Club)은 빠지고, 시작 순
			.andExpect(jsonPath("$.career", hasSize(4)))
			.andExpect(jsonPath("$.career[*].teamName",
					contains("Example Rovers U21", "Example Town F.C.", "Example City F.C.", "Arsenal F.C.")))
			.andExpect(jsonPath("$.career[*].fromYear", contains(2016, 2018, 2020, 2026)))
			.andExpect(jsonPath("$.career[1].toYear").value(2026))
			.andExpect(jsonPath("$.career[0].youth").value(true))
			.andExpect(jsonPath("$.career[2].loan").value(true))
			// 다른 리그 구단: team null, 한국어 라벨이 있으면 teamNameKo
			.andExpect(jsonPath("$.career[1].team").value(nullValue()))
			.andExpect(jsonPath("$.career[1].teamNameKo").value("예시 타운"))
			.andExpect(jsonPath("$.career[0].teamNameKo").value(nullValue()))
			// 우리 팀: 팀 요약, teamNameKo는 teams.name_ko(위키데이터 라벨이 아니라)
			.andExpect(jsonPath("$.career[3].team.id").value(57))
			.andExpect(jsonPath("$.career[3].teamNameKo").value("아스널"))
			.andExpect(jsonPath("$.career[3].toYear").value(nullValue()))
			.andExpect(jsonPath("$.career[*].current", contains(false, false, false, true)));
	}

	@Test
	void missingCurrentClubIsAddedFromTheFplJoinDate() throws Exception {
		// 끝 없는 유스 문장은 current가 아니다. 합류일(2024)이 위키백과 이적(2026-01-20)보다 먼저다
		call("/api/players/99008").andExpect(status().isOk())
			.andExpect(jsonPath("$.career", hasSize(3)))
			.andExpect(jsonPath("$.career[0].youth").value(true))
			.andExpect(jsonPath("$.career[*].current", contains(false, false, true)))
			.andExpect(jsonPath("$.career[2].team.id").value(57))
			.andExpect(jsonPath("$.career[2].fromYear").value(2024))
			.andExpect(jsonPath("$.career[2].toYear").value(nullValue()))
			.andExpect(jsonPath("$.career[2].teamName").value("Arsenal FC"))
			.andExpect(jsonPath("$.career[2].teamNameKo").value("아스널"))
			.andExpect(jsonPath("$.career[2].loan").value(false))
			.andExpect(jsonPath("$.career[2].current").value(true));
	}

	@Test
	void withoutAJoinDateTheLatestWikipediaMoveGivesTheYearAndLoan() throws Exception {
		call("/api/players/99211").andExpect(status().isOk())
			.andExpect(jsonPath("$.career", hasSize(1)))
			.andExpect(jsonPath("$.career[0].team.id").value(66))
			.andExpect(jsonPath("$.career[0].fromYear").value(2026))
			.andExpect(jsonPath("$.career[0].loan").value(true))
			.andExpect(jsonPath("$.career[0].current").value(true));
	}

	@Test
	void playerWhoLeftHasNoCurrentClub() throws Exception {
		// status u(계약 해지)는 FPL 팀이 아직 아스널이다. 위키데이터에 아스널 문장이 끝 없이 남아 있어도 current가 아니고
		// (리뷰 L8 후속), 지금 소속 줄도 붙이지 않는다(리뷰 L8). 위키데이터 문장만
		call("/api/players/99016").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.status").value("u"))
			.andExpect(jsonPath("$.player.team.id").value(57))
			.andExpect(jsonPath("$.career", hasSize(2)))
			.andExpect(jsonPath("$.career[*].teamName", contains("Arsenal F.C.", "Example Abroad FC")))
			.andExpect(jsonPath("$.career[0].team.id").value(57))
			.andExpect(jsonPath("$.career[0].toYear").value(nullValue()))
			.andExpect(jsonPath("$.career[*].current", contains(false, false)));
	}

	@Test
	void playerWithoutWikidataHasAnEmptyCareer() throws Exception {
		call("/api/players/99001").andExpect(status().isOk()).andExpect(jsonPath("$.career", hasSize(0)));
	}

}
