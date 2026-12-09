package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.LocalDate;
import java.time.Period;
import java.time.ZoneId;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

/**
 * 12-1 선수 정보(V14) 필드가 9곳 응답에 있는지. 값은 dev-seed.sql 끝의 선수 정보 UPDATE(Adams·Carter·Holt·Moreau·Baker).
 * 나이는 KST 오늘 기준이라 기대값도 오늘로 센다.
 */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class PlayerInfoApiTests {

	private static final String ADAMS_PHOTO = "https://media.api-sports.io/football/players/910013.png";

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	private static int ageToday(String born) {
		return Period.between(LocalDate.parse(born), LocalDate.now(ZoneId.of("Asia/Seoul"))).getYears();
	}

	// 선수 페이지·서랍: 7개 모두

	@Test
	void playerPageHasAllPlayerInfoFields() throws Exception {
		call("/api/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.nameKo").value("애덤스"))
			.andExpect(jsonPath("$.player.photoUrl").value(ADAMS_PHOTO))
			.andExpect(jsonPath("$.player.shirtNumber").value(9))
			// 날짜만 있는 값은 "YYYY-MM-DD"
			.andExpect(jsonPath("$.player.birthDate").value("2001-09-05"))
			.andExpect(jsonPath("$.player.age").value(ageToday("2001-09-05")))
			.andExpect(jsonPath("$.player.nationality").value("England"))
			.andExpect(jsonPath("$.player.nationalityKo").value("잉글랜드"));
	}

	@Test
	void playerPageBirthDateFollowsTheSourceRule() throws Exception {
		// Carter: FPL 1월 1일 → football-data의 같은 해 다른 날
		call("/api/players/99008").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.birthDate").value("2002-06-10"))
			.andExpect(jsonPath("$.player.age").value(ageToday("2002-06-10")));
		// Holt: 위키데이터가 football-data 편 → football-data
		call("/api/players/99001").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.birthDate").value("1995-01-19"));
	}

	@Test
	void missingInfoIsNullNotOmitted() throws Exception {
		// Baker: FPL 생년월일만 있다. 나머지는 null로 내려준다(필드를 빼지 않는다)
		call("/api/players/99108").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.birthDate").value("1999-12-31"))
			.andExpect(jsonPath("$.player.nameKo").value(nullValue()))
			.andExpect(content().string(containsString("\"nameKo\":null")))
			.andExpect(content().string(containsString("\"shirtNumber\":null")))
			.andExpect(content().string(containsString("\"nationality\":null")))
			.andExpect(content().string(containsString("\"nationalityKo\":null")));
		call("/api/players/99002").andExpect(status().isOk())
			.andExpect(content().string(containsString("\"birthDate\":null")))
			.andExpect(content().string(containsString("\"age\":null")));
	}

	@Test
	void drawerHasAllPlayerInfoFields() throws Exception {
		call("/api/matches/990011/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.nameKo").value("애덤스"))
			.andExpect(jsonPath("$.player.photoUrl").value(ADAMS_PHOTO))
			.andExpect(jsonPath("$.player.shirtNumber").value(9))
			.andExpect(jsonPath("$.player.birthDate").value("2001-09-05"))
			.andExpect(jsonPath("$.player.age").value(ageToday("2001-09-05")))
			.andExpect(jsonPath("$.player.nationality").value("England"))
			.andExpect(jsonPath("$.player.nationalityKo").value("잉글랜드"));
	}

	// 팀 상세: 스쿼드(7개), 주요 선발(3개), 결장(2개), 핵심 선수(nameKo)

	@Test
	void teamDetailCarriesPlayerInfo() throws Exception {
		call("/api/teams/57").andExpect(status().isOk())
			.andExpect(jsonPath("$.squad.fwd[0].webName").value("Adams"))
			.andExpect(jsonPath("$.squad.fwd[0].nameKo").value("애덤스"))
			.andExpect(jsonPath("$.squad.fwd[0].photoUrl").value(ADAMS_PHOTO))
			.andExpect(jsonPath("$.squad.fwd[0].shirtNumber").value(9))
			.andExpect(jsonPath("$.squad.fwd[0].birthDate").value("2001-09-05"))
			.andExpect(jsonPath("$.squad.fwd[0].age").value(ageToday("2001-09-05")))
			.andExpect(jsonPath("$.squad.fwd[0].nationalityKo").value("잉글랜드"))
			.andExpect(jsonPath("$.squad.fwd[1].nameKo").value(nullValue()))
			.andExpect(jsonPath("$.startingXI.lines.fwd[?(@.id == 99013)].nameKo", contains("애덤스")))
			.andExpect(jsonPath("$.startingXI.lines.fwd[?(@.id == 99013)].photoUrl", contains(ADAMS_PHOTO)))
			.andExpect(jsonPath("$.startingXI.lines.fwd[?(@.id == 99013)].shirtNumber", contains(9)))
			.andExpect(jsonPath("$.unavailable[?(@.webName == 'Moreau')].nameKo", contains("모로")))
			.andExpect(jsonPath("$.unavailable[?(@.webName == 'Moreau')].photoUrl", contains((Object) null)))
			.andExpect(jsonPath("$.keyPlayers[0].webName").value("Carter"))
			.andExpect(jsonPath("$.keyPlayers[0].nameKo").value("카터"));
	}

	// 결장 등번호 (12-09, 화면 결장 목록이 사진 대신 쓴다): 팀 상세·경기 상세 같은 레코드. 라인업·스쿼드처럼 players 값 그대로

	@Test
	void unavailablePlayersCarryTheirShirtNumberAsIsEvenWhenTwoShareOne() throws Exception {
		// 잠깐 바꾼다(이 클래스는 dev-seed를 한 번만 넣는다): 아스널 Novak(d)을 9번(같은 팀 Adams와 같은 번호),
		// 브라이턴 결장 Ndiaye(s)·Lopez(i) 둘 다 4번. Moreau·Yilmaz는 등번호 없음(null) 그대로
		jdbc.update("UPDATE players SET shirt_number = 9 WHERE player_id = 99009");
		jdbc.update("UPDATE players SET shirt_number = 4 WHERE player_id IN (99105, 99113)");
		try {
			call("/api/matches/990001").andExpect(status().isOk())
				.andExpect(jsonPath("$.unavailable.home[?(@.webName == 'Novak')].shirtNumber", contains(9)))
				.andExpect(jsonPath("$.unavailable.home[?(@.webName == 'Moreau')].shirtNumber", contains((Object) null)))
				.andExpect(jsonPath("$.unavailable.away[?(@.webName == 'Ndiaye')].shirtNumber", contains(4)))
				.andExpect(jsonPath("$.unavailable.away[?(@.webName == 'Lopez')].shirtNumber", contains(4)))
				.andExpect(jsonPath("$.unavailable.away[?(@.webName == 'Yilmaz')].shirtNumber", contains((Object) null)));
			call("/api/teams/57").andExpect(status().isOk())
				.andExpect(jsonPath("$.unavailable[?(@.webName == 'Novak')].shirtNumber", contains(9)))
				.andExpect(jsonPath("$.unavailable[?(@.webName == 'Moreau')].shirtNumber", contains((Object) null)))
				// 같은 번호인 Adams도 스쿼드에 그대로
				.andExpect(jsonPath("$.squad.fwd[?(@.webName == 'Adams')].shirtNumber", contains(9)));
			call("/api/teams/397").andExpect(status().isOk())
				.andExpect(jsonPath("$.unavailable[?(@.shirtNumber == 4)].webName", contains("Ndiaye", "Lopez")));
		}
		finally {
			jdbc.update("UPDATE players SET shirt_number = NULL WHERE player_id IN (99009, 99105, 99113)");
		}
	}

	// 경기: 라인업(3개), 득점자(2개)

	@Test
	void lineupPlayersCarryNameKoPhotoAndShirtNumber() throws Exception {
		call("/api/matches/990001/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.players[?(@.id == 99013)].nameKo", contains("애덤스")))
			.andExpect(jsonPath("$.home.players[?(@.id == 99013)].photoUrl", contains(ADAMS_PHOTO)))
			.andExpect(jsonPath("$.home.players[?(@.id == 99013)].shirtNumber", contains(9)))
			.andExpect(jsonPath("$.home.players[?(@.id == 99001)].shirtNumber", contains(1)))
			.andExpect(jsonPath("$.home.players[?(@.id == 99003)].nameKo", contains((Object) null)));
	}

	@Test
	void scorersCarryNameKoAndPhoto() throws Exception {
		call("/api/matches/990001").andExpect(status().isOk())
			.andExpect(jsonPath("$.scorers.home[*].webName", contains("Adams", "Carter")))
			.andExpect(jsonPath("$.scorers.home[*].nameKo", contains("애덤스", "카터")))
			.andExpect(jsonPath("$.scorers.home[0].photoUrl").value(ADAMS_PHOTO))
			.andExpect(jsonPath("$.scorers.away[0].nameKo").value(nullValue()))
			.andExpect(jsonPath("$.scorers.away[0].photoUrl").value(nullValue()));
	}

	// 선수 순위(2개)

	@Test
	void rankingRowsCarryNameKoAndPhoto() throws Exception {
		call("/api/players?sort=goals&limit=3").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[0].webName").value("Adams"))
			.andExpect(jsonPath("$.items[0].nameKo").value("애덤스"))
			.andExpect(jsonPath("$.items[0].photoUrl").value(ADAMS_PHOTO))
			.andExpect(jsonPath("$.items[1].nameKo").value(nullValue()));
	}

}
