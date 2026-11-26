package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.nullValue;
import static org.hamcrest.Matchers.hasItem;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

// 2-2b 팀 상세 startingXI·스쿼드 기준, 선수 페이지. 데이터는 dev-seed.sql
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class TeamPlayerApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	// startingXI

	@Test
	void startingXiUsesMostCommonConfigOverMostRecent() throws Exception {
		// 아스널: 4-3-3 두 번(990001, 990011), 4-4-2 한 번(990012, 가장 최근) → 4-3-3
		// Fontaine(u)은 선발 2회지만 후보에서 빠지고, 선발 1회인 Tanaka(90분)가 Reyes(70분)보다 앞선다
		call("/api/teams/57").andExpect(status().isOk())
			.andExpect(jsonPath("$.startingXI.basis").value("fpl-starts"))
			.andExpect(jsonPath("$.startingXI.formation").value(nullValue()))
			.andExpect(jsonPath("$.startingXI.lineConfig").value("4-3-3"))
			.andExpect(jsonPath("$.startingXI.configMatches").value(2))
			.andExpect(jsonPath("$.startingXI.matchCount").value(3))
			.andExpect(jsonPath("$.startingXI.lines.gkp[*].webName", contains("Holt")))
			.andExpect(jsonPath("$.startingXI.lines.def[*].webName", contains("Lindqvist", "Okafor", "Moreau", "Tanaka")))
			.andExpect(jsonPath("$.startingXI.lines.mid[*].webName", contains("Carter", "Novak", "Brennan")))
			.andExpect(jsonPath("$.startingXI.lines.fwd[*].webName", contains("Adams", "Ilic", "Mensah")))
			.andExpect(jsonPath("$.startingXI.lines.def[0].starts").value(3))
			.andExpect(jsonPath("$.startingXI.lines.def[0].minutes").value(270))
			.andExpect(jsonPath("$.startingXI.lines.def[3].starts").value(1))
			.andExpect(jsonPath("$.startingXI.lines.def[3].minutes").value(90))
			.andExpect(jsonPath("$.startingXI.lines.def[2].status").value("i"))
			// u·n 선수는 스쿼드에도 없다
			.andExpect(jsonPath("$.squad.def[*].webName", not(hasItem("Fontaine"))))
			.andExpect(jsonPath("$.squad.mid[*].webName", not(hasItem("Kerr"))));
	}

	@Test
	void startingXiTieGoesToMostRecentMatch() throws Exception {
		// 브라이턴: 4-4-2(990001, 10-31)와 4-5-1(990013, 11-03)이 1번씩 → 최근 4-5-1
		call("/api/teams/397").andExpect(status().isOk())
			.andExpect(jsonPath("$.startingXI.lineConfig").value("4-5-1"))
			.andExpect(jsonPath("$.startingXI.configMatches").value(1))
			.andExpect(jsonPath("$.startingXI.matchCount").value(2))
			.andExpect(jsonPath("$.startingXI.lines.def[*].webName", contains("Haddad", "Kowalski", "Quinn", "Fischer")))
			.andExpect(jsonPath("$.startingXI.lines.mid[*].webName", contains("Baker", "Osei", "Rossi", "Yilmaz", "Park")))
			.andExpect(jsonPath("$.startingXI.lines.fwd[*].webName", contains("Hughes")))
			// 부상·결장은 i·s·d만, 출전 시간 많은 순
			.andExpect(jsonPath("$.unavailable[*].webName", contains("Ndiaye", "Yilmaz", "Lopez")));
	}

	@Test
	void startingXiDoesNotPadWhenCandidatesRunOut() throws Exception {
		// 리버풀 4-3-3: 선발 FWD 중 Moss가 맨유로 이적해 FWD 후보는 2명뿐
		call("/api/teams/64").andExpect(status().isOk())
			.andExpect(jsonPath("$.startingXI.basis").value("fpl-starts"))
			.andExpect(jsonPath("$.startingXI.lineConfig").value("4-3-3"))
			.andExpect(jsonPath("$.startingXI.lines.def[*].webName", contains("Cole", "Foster", "Hart", "Mertens")))
			.andExpect(jsonPath("$.startingXI.lines.fwd[*].webName", contains("Silva", "Ward")));
	}

	@Test
	void startingXiDefaultsTo433FromSeasonTotals() throws Exception {
		// 첼시: 경기 기록이 없어 4-3-3 + players 시즌 누적
		call("/api/teams/61").andExpect(status().isOk())
			.andExpect(jsonPath("$.startingXI.basis").value("default"))
			.andExpect(jsonPath("$.startingXI.lineConfig").value("4-3-3"))
			.andExpect(jsonPath("$.startingXI.configMatches").value(0))
			.andExpect(jsonPath("$.startingXI.matchCount").value(0))
			.andExpect(jsonPath("$.startingXI.lines.gkp", hasSize(0)))
			.andExpect(jsonPath("$.startingXI.lines.def", hasSize(0)))
			.andExpect(jsonPath("$.startingXI.lines.mid[*].webName", contains("Palmer")))
			.andExpect(jsonPath("$.startingXI.lines.mid[0].starts").value(10))
			.andExpect(jsonPath("$.startingXI.lines.mid[0].minutes").value(870))
			.andExpect(jsonPath("$.startingXI.lines.fwd[*].webName", contains("Nunez")));
	}

	@Test
	@Transactional
	void matchesWithoutElevenStartersOrOneKeeperAreIgnored() throws Exception {
		// 첼시 선발 2명뿐인 경기는 유효하지 않아 여전히 default
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
				VALUES (990901, 2026, 9, '2026-10-25T14:00:00Z', 61, 62, 'FINISHED', 1, 0)
				""");
		jdbc.update("""
				INSERT INTO player_match_stats (player_id, match_id, team_id, started, minutes)
				VALUES (99401, 990901, 61, true, 90), (99402, 990901, 61, true, 90)
				""");
		call("/api/teams/61").andExpect(jsonPath("$.startingXI.basis").value("default"));
	}

	// GET /api/players/{id}

	@Test
	void playerPageHasSeasonStatsUpcomingAndMatchLog() throws Exception {
		call("/api/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.webName").value("Adams"))
			.andExpect(jsonPath("$.player.team.nameKo").value("아스널"))
			.andExpect(jsonPath("$.player.status").value("a"))
			.andExpect(jsonPath("$.player.newsAddedAt").value(nullValue()))
			// 5단계: API-Football 사진 (players.apifootball_id로 만든 주소)
			.andExpect(jsonPath("$.player.photoUrl").value("https://media.api-sports.io/football/players/910013.png"))
			// 5단계: 출전 경기 수 = 이번 시즌 경기 기록 수 (matchLog 길이)
			.andExpect(jsonPath("$.seasonStats.appearances").value(3))
			.andExpect(jsonPath("$.seasonStats.goals").value(10))
			.andExpect(jsonPath("$.seasonStats.starts").value(10))
			.andExpect(jsonPath("$.seasonStats.yellowCards").value(1))
			.andExpect(jsonPath("$.seasonStats.xg").value(8.4))
			.andExpect(jsonPath("$.upcoming[*].id", contains(990006, 990009)))
			// 9-a: 남은 경기의 표시용 예측에도 features 필드 (이 두 경기는 features가 없어 null)
			.andExpect(jsonPath("$.upcoming[0].prediction.features").value(nullValue()))
			// 킥오프 오름차순
			.andExpect(jsonPath("$.matchLog[*].matchId", contains(990001, 990011, 990012)))
			.andExpect(jsonPath("$.matchLog[1].opponent.id").value(58))
			.andExpect(jsonPath("$.matchLog[1].stats.goals").value(2))
			.andExpect(jsonPath("$.matchLog[2].homeAway").value("AWAY"));
	}

	@Test
	void playerPageUsesTeamAtTheTimeForHomeAway() throws Exception {
		// Moss: 지금은 맨유(66), 990002에는 리버풀(홈)로 출전
		call("/api/players/99211").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.team.id").value(66))
			// 짝이 없으면 사진은 null, 출전 경기 수는 이적 전 팀 기록도 센다
			.andExpect(jsonPath("$.player.photoUrl").value(nullValue()))
			.andExpect(jsonPath("$.seasonStats.appearances").value(1))
			.andExpect(jsonPath("$.matchLog[0].matchId").value(990002))
			.andExpect(jsonPath("$.matchLog[0].homeAway").value("HOME"))
			.andExpect(jsonPath("$.matchLog[0].opponent.id").value(65));
	}

	@Test
	void unknownPlayerIs404() throws Exception {
		call("/api/players/999").andExpect(status().isNotFound())
			.andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
			.andExpect(jsonPath("$.detail").value("Player 999 not found"));
		call("/api/players/abc").andExpect(status().isBadRequest());
	}

}
