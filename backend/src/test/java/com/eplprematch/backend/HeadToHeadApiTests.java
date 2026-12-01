package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.everyItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.is;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

// 경기 상세 headToHead의 지난 시즌 기록(fduk_results, 12-01). 테스트마다 넣은 행은 되돌린다(@Transactional).
// dev-seed의 맞대결과 섞이지 않게 dev-seed에 없는 팀 쌍만 쓴다. 팀의 fduk_name은 V5 값 그대로. 경기 id는 9905xx.
// 컨텍스트·컨테이너는 MatchCenterApiTests와 같다
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Transactional
class HeadToHeadApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(int matchId) throws Exception {
		return mvc.perform(get("/api/matches/" + matchId)).andExpect(status().isOk());
	}

	@Test
	void pastSeasonsOnlyComeFromFdukResults() throws Exception {
		// 뉴캐슬(67) 홈 - 토트넘(73) 원정. matches에는 맞대결이 없고 fduk_results에만 6경기 → 최신 5개(2023-12-10은 빠진다)
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status)
				VALUES (990501, 2026, 12, '2026-11-21T15:00:00Z', 67, 73, 'TIMED')
				""");
		jdbc.update("""
				INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
				VALUES (2025, '2026-04-11', 'Tottenham', 'Newcastle', 1, 2),
				       (2025, '2025-12-13', 'Newcastle', 'Tottenham', 2, 2),
				       (2024, '2025-04-13', 'Newcastle', 'Tottenham', 0, 2),
				       (2024, '2025-01-04', 'Tottenham', 'Newcastle', 1, 2),
				       (2023, '2024-04-13', 'Newcastle', 'Tottenham', 4, 0),
				       (2023, '2023-12-10', 'Tottenham', 'Newcastle', 4, 1)
				""");
		call(990501).andExpect(jsonPath("$.headToHead.matches", hasSize(5)))
			.andExpect(jsonPath("$.headToHead.matches[*].season", contains(2025, 2025, 2024, 2024, 2023)))
			.andExpect(jsonPath("$.headToHead.matches[*].kickoffAt", contains("2026-04-11T00:00:00Z",
					"2025-12-13T00:00:00Z", "2025-04-13T00:00:00Z", "2025-01-04T00:00:00Z", "2024-04-13T00:00:00Z")))
			.andExpect(jsonPath("$.headToHead.matches[*].id", everyItem(nullValue())))
			.andExpect(jsonPath("$.headToHead.matches[*].matchday", everyItem(nullValue())))
			.andExpect(jsonPath("$.headToHead.matches[*].prediction", everyItem(nullValue())))
			.andExpect(jsonPath("$.headToHead.matches[*].status", everyItem(is("FINISHED"))))
			// 팀은 지금 teams 기준 요약, 홈·원정과 점수는 그 경기 그대로
			.andExpect(jsonPath("$.headToHead.matches[0].home.id").value(73))
			.andExpect(jsonPath("$.headToHead.matches[0].home.tla").value("TOT"))
			.andExpect(jsonPath("$.headToHead.matches[0].away.id").value(67))
			.andExpect(jsonPath("$.headToHead.matches[0].away.nameKo").value("뉴캐슬 유나이티드"))
			.andExpect(jsonPath("$.headToHead.matches[0].homeScore").value(1))
			.andExpect(jsonPath("$.headToHead.matches[0].awayScore").value(2))
			// 뉴캐슬(이 경기 홈) 3승: 26-04-11·25-01-04 원정승, 24-04-13 홈승. 토트넘 1승(25-04-13 원정승), 무 1
			.andExpect(jsonPath("$.headToHead.homeWins").value(3))
			.andExpect(jsonPath("$.headToHead.draws").value(1))
			.andExpect(jsonPath("$.headToHead.awayWins").value(1))
			// 응답 원문: null인 키도 빠지지 않고 내려간다
			.andExpect(content().string(containsString("\"matches\":[{\"id\":null,\"season\":2025,\"matchday\":null,"
					+ "\"kickoffAt\":\"2026-04-11T00:00:00Z\",\"status\":\"FINISHED\",")))
			.andExpect(content().string(containsString("\"homeScore\":1,\"awayScore\":2,\"prediction\":null}")));
	}

	@Test
	void currentSeasonOnlyWhenFdukHasNoRowsForThePair() throws Exception {
		// 리버풀(64) 홈 - 에버턴(62) 원정. fduk_results에는 두 팀 중 한 팀만 나온 경기뿐 → matches 행만(id·matchday 있음)
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
				VALUES (990502, 2026, 14, '2026-12-05T15:00:00Z', 64, 62, 'TIMED', NULL, NULL),
				       (990512, 2026, 4, '2026-09-19T11:30:00Z', 62, 64, 'FINISHED', 0, 2)
				""");
		jdbc.update("""
				INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
				VALUES (2025, '2026-03-14', 'Liverpool', 'Man City', 1, 1),
				       (2025, '2026-02-07', 'Everton', 'Chelsea', 0, 1)
				""");
		call(990502).andExpect(jsonPath("$.headToHead.matches[*].id", contains(990512)))
			.andExpect(jsonPath("$.headToHead.matches[0].season").value(2026))
			.andExpect(jsonPath("$.headToHead.matches[0].matchday").value(4))
			.andExpect(jsonPath("$.headToHead.matches[0].kickoffAt").value("2026-09-19T11:30:00Z"))
			.andExpect(jsonPath("$.headToHead.homeWins").value(1))
			.andExpect(jsonPath("$.headToHead.draws").value(0))
			.andExpect(jsonPath("$.headToHead.awayWins").value(0));
	}

	@Test
	void currentSeasonRowsThenPastSeasonRowsNewestFirst() throws Exception {
		// 크리스탈 팰리스(354) 홈 - 애스턴 빌라(58) 원정. 이번 시즌 2개(matches) + 지난 시즌 3개(fduk), fduk의 24-12-21은 6번째라 빠진다
		// (한 시즌에 세 번 만나는 일정은 순서 확인용 가짜)
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
				VALUES (990503, 2026, 15, '2026-12-12T15:00:00Z', 354, 58, 'TIMED', NULL, NULL),
				       (990513, 2026, 5, '2026-09-26T14:00:00Z', 58, 354, 'FINISHED', 1, 1),
				       (990514, 2026, 10, '2026-10-31T15:00:00Z', 354, 58, 'FINISHED', 2, 0)
				""");
		jdbc.update("""
				INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
				VALUES (2025, '2026-03-21', 'Crystal Palace', 'Aston Villa', 2, 0),
				       (2025, '2025-10-25', 'Aston Villa', 'Crystal Palace', 2, 1),
				       (2024, '2025-05-06', 'Crystal Palace', 'Aston Villa', 4, 1),
				       (2024, '2024-12-21', 'Aston Villa', 'Crystal Palace', 3, 1)
				""");
		call(990503)
			.andExpect(jsonPath("$.headToHead.matches[*].id",
					contains(is(990514), is(990513), nullValue(), nullValue(), nullValue())))
			.andExpect(jsonPath("$.headToHead.matches[*].season", contains(2026, 2026, 2025, 2025, 2024)))
			.andExpect(jsonPath("$.headToHead.matches[*].matchday",
					contains(is(10), is(5), nullValue(), nullValue(), nullValue())))
			.andExpect(jsonPath("$.headToHead.matches[*].kickoffAt", contains("2026-10-31T15:00:00Z",
					"2026-09-26T14:00:00Z", "2026-03-21T00:00:00Z", "2025-10-25T00:00:00Z", "2025-05-06T00:00:00Z")))
			// 팰리스(이 경기 홈) 3승: 990514, 26-03-21, 25-05-06. 빌라 1승(25-10-25), 무 1(990513)
			.andExpect(jsonPath("$.headToHead.homeWins").value(3))
			.andExpect(jsonPath("$.headToHead.draws").value(1))
			.andExpect(jsonPath("$.headToHead.awayWins").value(1));
	}

	@Test
	void winsCountForThisMatchSidesEvenWhenPastVenueWasReversed() throws Exception {
		// 990504: 맨시티(65) 홈 - 맨유(66) 원정. 990509는 홈·원정이 반대인 경기
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status)
				VALUES (990504, 2026, 16, '2026-12-19T17:30:00Z', 65, 66, 'TIMED'),
				       (990509, 2026, 30, '2027-03-13T15:00:00Z', 66, 65, 'TIMED')
				""");
		jdbc.update("""
				INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
				VALUES (2025, '2026-01-17', 'Man United', 'Man City', 2, 0),
				       (2025, '2025-09-14', 'Man City', 'Man United', 3, 0),
				       (2024, '2025-04-06', 'Man United', 'Man City', 0, 0),
				       (2024, '2024-12-15', 'Man City', 'Man United', 1, 2)
				""");
		// 맨유가 홈에서 이긴 26-01-17은 이 경기의 원정팀(맨유) 승. 맨시티 1승(25-09-14), 맨유 2승(26-01-17, 24-12-15)
		call(990504).andExpect(jsonPath("$.headToHead.matches[0].home.id").value(66))
			.andExpect(jsonPath("$.headToHead.matches[0].homeScore").value(2))
			.andExpect(jsonPath("$.headToHead.homeWins").value(1))
			.andExpect(jsonPath("$.headToHead.draws").value(1))
			.andExpect(jsonPath("$.headToHead.awayWins").value(2));
		// 같은 기록이라도 홈·원정이 바뀐 경기에서는 승수가 바뀐다
		call(990509).andExpect(jsonPath("$.headToHead.matches", hasSize(4)))
			.andExpect(jsonPath("$.headToHead.homeWins").value(2))
			.andExpect(jsonPath("$.headToHead.draws").value(1))
			.andExpect(jsonPath("$.headToHead.awayWins").value(1));
	}

	@Test
	void pastResultsOnOrAfterKickoffUkDateAreExcluded() throws Exception {
		// 풀럼(63) 홈 - 첼시(61) 원정, 킥오프 2026-08-22T23:30Z = 영국 8월 23일 00:30(BST).
		// 실제로는 시즌 조건(season < 2026)이 먼저 걸러 날짜 경계에 닿지 않는다. 날짜 조건만 보려고 지난 시즌 행에 이 경기 근처
		// 날짜를 붙인 가짜 일정이다. 26-09-19(뒤)와 26-08-23(같은 영국 날짜)은 빠지고, 26-08-22는 UTC 날짜는 같지만 영국
		// 날짜로는 앞이라 들어간다
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status)
				VALUES (990505, 2026, 2, '2026-08-22T23:30:00Z', 63, 61, 'TIMED')
				""");
		jdbc.update("""
				INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
				VALUES (2025, '2026-08-23', 'Fulham', 'Chelsea', 1, 2),
				       (2025, '2026-08-22', 'Chelsea', 'Fulham', 1, 1),
				       (2024, '2026-09-19', 'Chelsea', 'Fulham', 2, 0),
				       (2024, '2025-04-20', 'Fulham', 'Chelsea', 0, 1)
				""");
		call(990505)
			.andExpect(jsonPath("$.headToHead.matches[*].kickoffAt",
					contains("2026-08-22T00:00:00Z", "2025-04-20T00:00:00Z")))
			.andExpect(jsonPath("$.headToHead.homeWins").value(0))
			.andExpect(jsonPath("$.headToHead.draws").value(1))
			.andExpect(jsonPath("$.headToHead.awayWins").value(1));
	}

	@Test
	void teamWithoutFdukNameGetsMatchesRowsOnly() throws Exception {
		// 리즈(341) 홈 - 선덜랜드(71) 원정
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
				VALUES (990506, 2026, 17, '2026-12-26T15:00:00Z', 341, 71, 'TIMED', NULL, NULL),
				       (990516, 2026, 6, '2026-10-03T14:00:00Z', 71, 341, 'FINISHED', 1, 0)
				""");
		jdbc.update("""
				INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
				VALUES (2025, '2026-02-21', 'Leeds', 'Sunderland', 2, 1),
				       (2025, '2025-11-08', 'Sunderland', 'Leeds', 0, 0)
				""");
		// 두 팀 다 이름이 있으면 지난 시즌 2개가 붙는다
		call(990506).andExpect(jsonPath("$.headToHead.matches[*].id", contains(is(990516), nullValue(), nullValue())));
		// 선덜랜드의 fduk_name이 없으면 오류 없이 matches 행만
		jdbc.update("UPDATE teams SET fduk_name = NULL WHERE team_id = 71");
		call(990506).andExpect(jsonPath("$.headToHead.matches[*].id", contains(990516)))
			.andExpect(jsonPath("$.headToHead.homeWins").value(0))
			.andExpect(jsonPath("$.headToHead.draws").value(0))
			.andExpect(jsonPath("$.headToHead.awayWins").value(1));
	}

	@Test
	void gameInBothTablesComesFromTheTableForItsSeasonOnce() throws Exception {
		// 본머스(1044) 홈 - 브렌트퍼드(402) 원정. 2025/26 경기는 운영 DB에서도 matches와 fduk_results에 다 있다
		// 지난 시즌(2025) 990517(25-12-06)은 matches에도 있지만 fduk 행(id null)으로 한 번만 나온다.
		// 반대로 이번 시즌(2026) 990518(26-10-03)은 fduk에 있어도 matches 행(id 있음)으로 한 번만 나온다
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
				VALUES (990507, 2026, 18, '2027-01-02T15:00:00Z', 1044, 402, 'TIMED', NULL, NULL),
				       (990517, 2025, 15, '2025-12-06T15:00:00Z', 402, 1044, 'FINISHED', 1, 3),
				       (990518, 2026, 6, '2026-10-03T14:00:00Z', 402, 1044, 'FINISHED', 0, 0)
				""");
		jdbc.update("""
				INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
				VALUES (2026, '2026-10-03', 'Brentford', 'Bournemouth', 0, 0),
				       (2025, '2026-04-25', 'Bournemouth', 'Brentford', 2, 2),
				       (2025, '2025-12-06', 'Brentford', 'Bournemouth', 1, 3),
				       (2024, '2025-01-18', 'Bournemouth', 'Brentford', 0, 1)
				""");
		call(990507)
			.andExpect(jsonPath("$.headToHead.matches[*].id",
					contains(is(990518), nullValue(), nullValue(), nullValue())))
			.andExpect(jsonPath("$.headToHead.matches[*].kickoffAt", contains("2026-10-03T14:00:00Z",
					"2026-04-25T00:00:00Z", "2025-12-06T00:00:00Z", "2025-01-18T00:00:00Z")))
			// 본머스(이 경기 홈) 1승(25-12-06 원정승), 무 2, 브렌트퍼드 1승(25-01-18 원정승)
			.andExpect(jsonPath("$.headToHead.homeWins").value(1))
			.andExpect(jsonPath("$.headToHead.draws").value(2))
			.andExpect(jsonPath("$.headToHead.awayWins").value(1));
	}

}
