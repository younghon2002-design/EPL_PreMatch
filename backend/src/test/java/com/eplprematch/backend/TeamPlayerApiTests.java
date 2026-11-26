package com.eplprematch.backend;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.everyItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.nullValue;
import static org.hamcrest.Matchers.hasItem;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.hamcrest.CustomTypeSafeMatcher;
import org.hamcrest.Matcher;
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

	/** 숫자 근사 비교: JSON 파서가 긴 소수는 BigDecimal, 짧은 소수는 Double로 돌려주므로 Number로 본다 */
	private static Matcher<Object> near(double expected) {
		return new CustomTypeSafeMatcher<>("a number within 1e-9 of " + expected) {
			@Override
			protected boolean matchesSafely(Object item) {
				return item instanceof Number n && Math.abs(n.doubleValue() - expected) < 1e-9;
			}
		};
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

	// keyPlayers와 비중 (11-26 팀원 정의, PlayerShareService): 그 팀의 끝난 경기마다 w = 0.5^(age/10)
	// 아스널 끝난 경기는 킥오프 늦은 순으로 990012(age 0), 990011(1), 990001(2). dev-seed 기록은 경기마다
	// xg = 0.05 + 0.35 × 골, xa = 0.04 + 0.30 × 도움, dfnShare의 pw는 GKP·DEF 1, MID 0.5, FWD 0.
	// 기대값은 scratchpad의 독립 Python 계산(oracle_shares.py, 같은 dev-seed를 올린 PostgreSQL)에서 옮겼다

	@Test
	void keyPlayersAreTheSixLargestWeightedSharesKeepersIncluded() throws Exception {
		call("/api/teams/57").andExpect(status().isOk())
			// u(Fontaine)·n(Kerr)만 빼고 GK(Holt)와 부상(Moreau i)은 넣는다. att + dfn 큰 순 6명
			.andExpect(jsonPath("$.keyPlayers[*].webName",
					contains("Carter", "Okafor", "Lindqvist", "Adams", "Holt", "Moreau")))
			.andExpect(jsonPath("$.keyPlayers[0].position").value("MID"))
			.andExpect(jsonPath("$.keyPlayers[0].status").value("a"))
			// xg·xa는 표시용: 가중치 없는 그 팀 소속 시즌 합
			.andExpect(jsonPath("$.keyPlayers[0].xg").value(0.5))
			.andExpect(jsonPath("$.keyPlayers[0].xa").value(1.02))
			// 소수 4자리
			.andExpect(jsonPath("$.keyPlayers[0].attShare").value(near(0.2321)))
			.andExpect(jsonPath("$.keyPlayers[0].dfnShare").value(near(0.0755)))
			.andExpect(jsonPath("$.keyPlayers[0].photoUrl")
				.value("https://media.api-sports.io/football/players/910008.png"))
			.andExpect(jsonPath("$.keyPlayers[1].photoUrl").value(nullValue()))
			.andExpect(jsonPath("$.keyPlayers[1].attShare").value(near(0.0884)))
			.andExpect(jsonPath("$.keyPlayers[1].dfnShare").value(near(0.1509)))
			.andExpect(jsonPath("$.keyPlayers[3].dfnShare").value(0.0))
			.andExpect(jsonPath("$.keyPlayers[4].position").value("GKP"))
			.andExpect(jsonPath("$.keyPlayers[4].dfnShare").value(near(0.1509)))
			.andExpect(jsonPath("$.keyPlayers[5].status").value("i"))
			// 결장 목록에도 같은 비중 (Moreau i, Novak d: MID라 dfnShare가 0이 아니다)
			.andExpect(jsonPath("$.unavailable[?(@.webName == 'Moreau')].attShare", contains(near(0.027))))
			.andExpect(jsonPath("$.unavailable[?(@.webName == 'Moreau')].dfnShare", contains(near(0.0971))))
			.andExpect(jsonPath("$.unavailable[?(@.webName == 'Novak')].dfnShare", contains(near(0.0755))));
	}

	@Test
	void keepersCountAndEqualSharesGoByName() throws Exception {
		// 맨시티 990002 한 경기: Berg 1골, Alvarez 1도움, 나머지는 같은 기록. GK Dubois와 DEF 4명은 att·dfn·가중 출전이
		// 모두 같아 이름순(Dubois, Lund, Price, Shaw 다음 Webb은 7위)
		call("/api/teams/65").andExpect(status().isOk())
			.andExpect(jsonPath("$.keyPlayers[*].webName",
					contains("Alvarez", "Berg", "Dubois", "Lund", "Price", "Shaw")))
			.andExpect(jsonPath("$.keyPlayers[2].attShare").value(near(0.0549)))
			.andExpect(jsonPath("$.keyPlayers[2].dfnShare").value(near(0.1429)));
		// 브라이턴: Haddad·Kowalski·Quinn·Vermeer(GK)가 모두 같아 이름순으로 3~6위
		call("/api/teams/397").andExpect(status().isOk())
			.andExpect(jsonPath("$.keyPlayers[*].webName",
					contains("Baker", "Rossi", "Haddad", "Kowalski", "Quinn", "Vermeer")));
	}

	@Test
	@Transactional
	void leaversDropOutInjuredStayAndWeightedMinutesCount() throws Exception {
		jdbc.update("UPDATE players SET status = 'u' WHERE player_id = 99008");        // Carter 이적
		jdbc.update("UPDATE players SET status = 'i' WHERE player_id = 99013");        // Adams 부상
		// Lindqvist가 가장 최근 경기(age 0)에서 80분: dfnShare가 줄고 분모도 줄어 다른 수비수 값이 오른다
		jdbc.update("UPDATE player_match_stats SET minutes = 80 WHERE player_id = 99004 AND match_id = 990012");
		call("/api/teams/57").andExpect(status().isOk())
			.andExpect(jsonPath("$.keyPlayers[*].webName",
					contains("Okafor", "Lindqvist", "Adams", "Holt", "Moreau", "Novak")))
			.andExpect(jsonPath("$.keyPlayers[0].dfnShare").value(near(0.1519)))
			.andExpect(jsonPath("$.keyPlayers[1].dfnShare").value(near(0.1458)))
			.andExpect(jsonPath("$.keyPlayers[2].status").value("i"));
	}

	@Test
	@Transactional
	void recordsWithoutAnyXgGiveNullAttackShares() throws Exception {
		// 맨시티 기록은 있지만 xg·xa가 모두 비면 공격 분모가 0 → attShare null, 출전 시간이 있으니 dfnShare는 값.
		// 수비 분모 = GK·DEF 5명 × 90 + MID 4명 × 0.5 × 90 = 630 (FWD 0) → Lund 90 / 630
		jdbc.update("UPDATE player_match_stats SET xg = NULL, xa = NULL WHERE team_id = 65");
		call("/api/teams/65").andExpect(status().isOk())
			.andExpect(jsonPath("$.keyPlayers[*].attShare", everyItem(nullValue())))
			.andExpect(jsonPath("$.keyPlayers[*].webName",
					contains("Dubois", "Lund", "Price", "Shaw", "Webb", "Alvarez")))
			.andExpect(jsonPath("$.keyPlayers[?(@.webName == 'Lund')].dfnShare", contains(near(0.1429))))
			.andExpect(jsonPath("$.keyPlayers[0].xg").value(0));
	}

	@Test
	void keyPlayersWithoutTeamRecordsHaveNullShares() throws Exception {
		// 첼시(61)는 끝난 경기(990004)가 있지만 선수 기록이 없다: 분모가 0이라 비중·xg가 null, 6명보다 적어도 그대로, 이름순
		call("/api/teams/61").andExpect(status().isOk())
			.andExpect(jsonPath("$.keyPlayers[*].webName", contains("Nunez", "Palmer")))
			.andExpect(jsonPath("$.keyPlayers[*].attShare", contains(nullValue(), nullValue())))
			.andExpect(jsonPath("$.keyPlayers[*].dfnShare", contains(nullValue(), nullValue())))
			.andExpect(jsonPath("$.keyPlayers[0].xg").value(nullValue()))
			.andExpect(jsonPath("$.unavailable[0].webName").value("Nunez"))
			.andExpect(jsonPath("$.unavailable[0].attShare").value(nullValue()));
	}

	@Test
	void playerPageRankIsTheKeyPlayerOrder() throws Exception {
		// shareRank = keyPlayers와 같은 순서의 자리 (공동 순위 없음): 1~6이면 keyPlayers에 있다
		call("/api/players/99013").andExpect(jsonPath("$.player.attShare").value(near(0.2009)))
			.andExpect(jsonPath("$.player.dfnShare").value(0.0))
			.andExpect(jsonPath("$.player.shareRank").value(4));
		call("/api/players/99003").andExpect(jsonPath("$.player.shareRank").value(2));
		call("/api/players/99004").andExpect(jsonPath("$.player.shareRank").value(3));
		call("/api/players/99001").andExpect(jsonPath("$.player.shareRank").value(5))
			.andExpect(jsonPath("$.player.dfnShare").value(near(0.1509)));
		call("/api/players/99009").andExpect(jsonPath("$.player.shareRank").value(7));
		// 그 팀 기록이 없는 선수는 (분모가 있으므로) 0, 스쿼드 15명 가운데 맨 뒤
		call("/api/players/99002").andExpect(jsonPath("$.player.attShare").value(0.0))
			.andExpect(jsonPath("$.player.dfnShare").value(0.0))
			.andExpect(jsonPath("$.player.shareRank").value(15));
		// 스쿼드 밖(u) 선수는 비중은 있어도 순위가 없다
		call("/api/players/99016").andExpect(jsonPath("$.player.attShare").value(near(0.027)))
			.andExpect(jsonPath("$.player.shareRank").value(nullValue()));
		// 지금 소속 팀(맨유)의 기록이 없으면 비중·순위 null (리버풀 때 기록은 리버풀 몫)
		call("/api/players/99211").andExpect(jsonPath("$.player.attShare").value(nullValue()))
			.andExpect(jsonPath("$.player.shareRank").value(nullValue()));
	}

	@Test
	void matchDetailUnavailableHasShares() throws Exception {
		call("/api/matches/990006").andExpect(status().isOk())
			.andExpect(jsonPath("$.unavailable.away[?(@.webName == 'Moreau')].attShare", contains(near(0.027))))
			.andExpect(jsonPath("$.unavailable.away[?(@.webName == 'Novak')].attShare", contains(near(0.0419))));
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
	void aTransferredPlayersRecordsStayWithTheTeamHePlayedFor() throws Exception {
		// 11-27 리뷰 K1. Moss(99211)는 990002에 리버풀(64)로 뛰고 맨유(66)로 이적했다. 비중은 player_match_stats.team_id가
		// 그 팀인 행만 쓴다: 맨유에는 그 팀 소속 기록이 하나도 없어 Moss의 비중·순위는 null이다(리버풀 기록이 맨유로 따라오면
		// attShare 1, shareRank 1이 된다). 리버풀 분모에는 Moss의 기록이 남는다: 선발 11명 × (xg 0.05 + xa 0.04) + 득점 0.35
		// + 도움 0.30 = 1.64, Ward 0.09 / 1.64 = 0.0549 (Moss를 빼면 0.09 / 1.55 = 0.0581)
		call("/api/players/99211").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.team.id").value(66))
			.andExpect(jsonPath("$.player.attShare").value(nullValue()))
			.andExpect(jsonPath("$.player.dfnShare").value(nullValue()))
			.andExpect(jsonPath("$.player.shareRank").value(nullValue()));
		call("/api/teams/66").andExpect(status().isOk())
			.andExpect(jsonPath("$.keyPlayers[?(@.webName == 'Moss')].xg", contains(nullValue())))
			.andExpect(jsonPath("$.keyPlayers[?(@.webName == 'Moss')].attShare", contains(nullValue())));
		call("/api/teams/64").andExpect(status().isOk())
			.andExpect(jsonPath("$.keyPlayers[*].webName", not(hasItem("Moss"))));
		call("/api/players/99210").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.team.id").value(64))
			.andExpect(jsonPath("$.player.attShare").value(near(0.0549)));
	}

	@Test
	void unknownPlayerIs404() throws Exception {
		call("/api/players/999").andExpect(status().isNotFound())
			.andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
			.andExpect(jsonPath("$.detail").value("Player 999 not found"));
		call("/api/players/abc").andExpect(status().isBadRequest());
	}

}
