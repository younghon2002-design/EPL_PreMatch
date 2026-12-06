package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.closeTo;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.endsWith;
import static org.hamcrest.Matchers.everyItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.is;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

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

import com.eplprematch.backend.vote.VoteService;
import com.eplprematch.backend.vote.VoteTotals;

// 2-2b 경기 중심 API. 데이터는 dev-seed.sql (ListApiTests와 같은 컨텍스트·컨테이너를 쓴다)
// 화면 모델은 기본값 elo-baseline-v1. logreg-v1을 화면 모델로 둔 경우는 AccuracyLogregTests
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class MatchCenterApiTests {

	private static final MediaType PROBLEM = MediaType.APPLICATION_PROBLEM_JSON;

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@Autowired
	private VoteService votes;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	private ResultActions vote(int matchId, String body) throws Exception {
		return mvc.perform(post("/api/matches/" + matchId + "/vote").contentType(MediaType.APPLICATION_JSON).content(body));
	}

	// 1) GET /api/matches/{id}

	@Test
	void finishedMatchDetailHasAllSections() throws Exception {
		call("/api/matches/990001").andExpect(status().isOk())
			.andExpect(jsonPath("$.match.id").value(990001))
			.andExpect(jsonPath("$.match.home.tla").value("ARS"))
			.andExpect(jsonPath("$.match.homeScore").value(2))
			.andExpect(jsonPath("$.match.updatedAt", endsWith("Z")))
			.andExpect(jsonPath("$.match.prediction.pHome").value(0.55))
			// 득점자: 득점 수 → 이름순
			.andExpect(jsonPath("$.scorers.home[*].webName", contains("Adams", "Carter")))
			.andExpect(jsonPath("$.scorers.away[*].webName", contains("Baker")))
			.andExpect(jsonPath("$.scorers.away[0].goals").value(1))
			.andExpect(jsonPath("$.comparison.home.position").value(1))
			.andExpect(jsonPath("$.comparison.away.team.id").value(397))
			.andExpect(jsonPath("$.comparison.away.form").value("L,W,D,W,W"))
			// 부상·결장: i·s·d, 출전 시간 많은 순
			.andExpect(jsonPath("$.unavailable.home[*].webName", contains("Novak", "Moreau")))
			.andExpect(jsonPath("$.unavailable.away[*].webName", contains("Ndiaye", "Yilmaz", "Lopez")))
			// 경기 통계는 원본 jsonb 그대로
			.andExpect(jsonPath("$.stats.home[2].type").value("Ball Possession"))
			.andExpect(jsonPath("$.stats.home[2].value").value("58%"))
			.andExpect(jsonPath("$.stats.away[5].value").value(1))
			.andExpect(jsonPath("$.stats.fetchedAt").value("2026-11-01T01:00:00Z"))
			// 확률은 match.prediction 하나뿐 (최상위 prediction은 2-2b 보완에서 제거)
			.andExpect(jsonPath("$.prediction").doesNotExist())
			.andExpect(jsonPath("$.match.prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.match.prediction.pAway").value(0.2))
			// 9-a 확률 변화 기록: 표시 모델(elo)의 인정되는 이력, 같은 값이 이어진 10-29는 접히고 킥오프 뒤 16:00은 빠진다
			.andExpect(jsonPath("$.predictionHistory", hasSize(2)))
			.andExpect(jsonPath("$.predictionHistory[0].predictedAt").value("2026-10-28T09:00:00Z"))
			.andExpect(jsonPath("$.predictionHistory[0].pHome").value(0.52))
			.andExpect(jsonPath("$.predictionHistory[0].reason").value("FIRST"))
			.andExpect(jsonPath("$.predictionHistory[1].predictedAt").value("2026-10-31T13:30:00Z"))
			.andExpect(jsonPath("$.predictionHistory[1].reason").value("UPDATE"))
			// 마지막 기록의 확률 = 화면 확률
			.andExpect(jsonPath("$.predictionHistory[1].pHome").value(0.55))
			.andExpect(jsonPath("$.predictionHistory[1].pDraw").value(0.25))
			.andExpect(jsonPath("$.predictionHistory[1].pAway").value(0.2))
			.andExpect(jsonPath("$.modelScore.accuracy.matchCount").value(6))
			.andExpect(jsonPath("$.vote.home").value(12))
			.andExpect(jsonPath("$.vote.total").value(20))
			.andExpect(jsonPath("$.vote.open").value(false))
			.andExpect(jsonPath("$.result.actual").value("HOME"))
			.andExpect(jsonPath("$.result.aiPick").value("HOME"))
			.andExpect(jsonPath("$.result.aiHit").value(true))
			.andExpect(jsonPath("$.result.fanPick").value("HOME"))
			.andExpect(jsonPath("$.result.fanHit").value(true));
	}

	@Test
	void headToHeadIsLastFiveBeforeKickoffCountedForThisHomeTeam() throws Exception {
		// 이번 시즌(2026) 맞대결이 없어 모두 지난 시즌 fduk_results 행이다. 23-12-17은 6번째라 빠짐.
		// matches에 있는 같은 경기(990101~990106, 지난 시즌)는 쓰지 않으므로 id는 모두 null
		call("/api/matches/990001").andExpect(status().isOk())
			.andExpect(jsonPath("$.headToHead.matches[*].kickoffAt", contains("2026-01-10T00:00:00Z",
					"2025-09-20T00:00:00Z", "2025-03-01T00:00:00Z", "2024-10-05T00:00:00Z", "2024-04-06T00:00:00Z")))
			.andExpect(jsonPath("$.headToHead.matches[*].id", everyItem(nullValue())))
			.andExpect(jsonPath("$.headToHead.matches[0].season").value(2025))
			// 아스널(이 경기 홈) 3승: 25-09-20·24-10-05 홈승, 24-04-06 원정승. 브라이턴 1승(25-03-01), 무 1
			.andExpect(jsonPath("$.headToHead.homeWins").value(3))
			.andExpect(jsonPath("$.headToHead.draws").value(1))
			.andExpect(jsonPath("$.headToHead.awayWins").value(1))
			// docs/api/2-2b-examples.md 3의 headToHead 첫 행
			.andExpect(content().string(containsString("\"headToHead\":{\"matches\":[{\"id\":null,\"season\":2025,"
					+ "\"matchday\":null,\"kickoffAt\":\"2026-01-10T00:00:00Z\",\"status\":\"FINISHED\",\"home\":{\"id\":397,")))
			.andExpect(content().string(containsString("\"tla\":\"ARS\",\"nameKo\":\"아스널\","
					+ "\"crestUrl\":\"https://crests.football-data.org/57.png\"},\"homeScore\":1,\"awayScore\":1,"
					+ "\"prediction\":null},{\"id\":null,\"season\":2025")));
	}

	@Test
	void resultBadgesForMissFanSplitAndNoVotes() throws Exception {
		call("/api/matches/990003").andExpect(jsonPath("$.result.actual").value("AWAY"))
			.andExpect(jsonPath("$.result.aiPick").value("HOME"))
			.andExpect(jsonPath("$.result.aiHit").value(false))
			.andExpect(jsonPath("$.result.fanPick").value("HOME"))
			.andExpect(jsonPath("$.result.fanHit").value(false));
		call("/api/matches/990004").andExpect(jsonPath("$.result.fanPick").value("SPLIT"))
			.andExpect(jsonPath("$.result.fanHit").value(nullValue()));
		call("/api/matches/990011").andExpect(jsonPath("$.vote.total").value(0))
			.andExpect(jsonPath("$.result.fanPick").value(nullValue()))
			.andExpect(jsonPath("$.result.fanHit").value(nullValue()));
	}

	@Test
	void finishedMatchWithoutPredictionOrStats() throws Exception {
		// 990002의 elo·logreg는 둘 다 킥오프 뒤에 계산돼 인정되지 않는다
		call("/api/matches/990002").andExpect(status().isOk())
			.andExpect(jsonPath("$.match.prediction").value(nullValue()))
			// 9-a: 보인 확률이 없으면 확률 변화 기록도 [] (이력 행은 있지만 킥오프 뒤 계산이라 인정되지 않는다)
			.andExpect(jsonPath("$.predictionHistory", hasSize(0)))
			.andExpect(content().string(containsString("\"predictionHistory\":[]")))
			.andExpect(jsonPath("$.stats").value(nullValue()))
			.andExpect(jsonPath("$.headToHead.matches", hasSize(0)))
			.andExpect(jsonPath("$.headToHead.homeWins").value(0))
			.andExpect(jsonPath("$.scorers.home[*].webName", contains("Silva")))
			.andExpect(jsonPath("$.scorers.away[*].webName", contains("Berg")))
			.andExpect(jsonPath("$.unavailable.home[*].webName", contains("Mertens")))
			.andExpect(jsonPath("$.unavailable.away[*].webName", contains("Lund")))
			.andExpect(jsonPath("$.result.actual").value("DRAW"))
			.andExpect(jsonPath("$.result.aiPick").value(nullValue()))
			.andExpect(jsonPath("$.result.aiHit").value(nullValue()))
			.andExpect(jsonPath("$.result.fanPick").value("DRAW"))
			.andExpect(jsonPath("$.result.fanHit").value(true));
		// 상대 팀 선수 기록이 없으면 그쪽 득점자는 빈 배열
		call("/api/matches/990012").andExpect(jsonPath("$.scorers.home", hasSize(0)))
			.andExpect(jsonPath("$.scorers.away[*].webName", contains("Ilic")));
	}

	@Test
	void upcomingMatchDetailIsOpenWithoutResult() throws Exception {
		call("/api/matches/990005").andExpect(status().isOk())
			.andExpect(jsonPath("$.result").value(nullValue()))
			.andExpect(jsonPath("$.vote.open").value(true))
			.andExpect(jsonPath("$.vote.total").value(0))
			.andExpect(jsonPath("$.match.prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.match.prediction.pHome").value(0.31))
			// 9-a: 상세의 match.prediction에도 features (목록과 같은 표시용 예측)
			.andExpect(jsonPath("$.match.prediction.features.eloHome").value(1712.3))
			// 기본 설정(elo)이면 기록도 elo 이력이다. 990005에 있는 xg-poisson-v1 이력은 섞이지 않는다
			.andExpect(jsonPath("$.predictionHistory", hasSize(1)))
			.andExpect(jsonPath("$.predictionHistory[0].pHome").value(0.31))
			.andExpect(jsonPath("$.predictionHistory[0].reason").value("FIRST"))
			.andExpect(jsonPath("$.scorers.home", hasSize(0)))
			.andExpect(content().string(containsString("\"stats\":null")));
		call("/api/matches/990015").andExpect(jsonPath("$.vote.open").value(false));
	}

	@Test
	void predictionsComputedAfterKickoffAreIgnoredWithBaselineModel() throws Exception {
		// 기본 설정(elo-baseline-v1)에서도 같은 규칙: 990002는 elo 행이 있지만 킥오프 뒤라 목록·상세 모두 null
		call("/api/matches?team=64&matchday=10").andExpect(jsonPath("$.items[0].id").value(990002))
			.andExpect(jsonPath("$.items[0].prediction").value(nullValue()));
		// 990013은 logreg가 킥오프 뒤지만 설정 모델이 elo라 영향 없음
		call("/api/matches/990013").andExpect(jsonPath("$.match.prediction.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.match.prediction.pAway").value(0.48))
			.andExpect(jsonPath("$.result.aiPick").value("AWAY"))
			.andExpect(jsonPath("$.result.aiHit").value(true));
		// 목록의 표시용 예측에도 modelVersion이 붙는다
		call("/api/matches?team=57&matchday=11").andExpect(jsonPath("$.items[0].prediction.modelVersion").value("elo-baseline-v1"));
	}

	@Test
	void unknownMatchIs404() throws Exception {
		call("/api/matches/999").andExpect(status().isNotFound())
			.andExpect(content().contentTypeCompatibleWith(PROBLEM))
			.andExpect(jsonPath("$.detail").value("Match 999 not found"));
		call("/api/matches/abc").andExpect(status().isBadRequest());
	}

	// 2) GET /api/matches/{id}/lineups

	@Test
	void lineupsShowLatestStageWithInPredicted() throws Exception {
		call("/api/matches/990001/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.team.id").value(57))
			.andExpect(jsonPath("$.home.kind").value("actual"))
			.andExpect(jsonPath("$.home.formation").value("4-3-3"))
			.andExpect(jsonPath("$.home.method").value("fpl-actual"))
			.andExpect(jsonPath("$.home.hitCount").value(9))
			.andExpect(jsonPath("$.home.available", contains("predicted", "actual")))
			.andExpect(jsonPath("$.home.players", hasSize(11)))
			.andExpect(jsonPath("$.home.players[0].webName").value("Holt"))
			.andExpect(jsonPath("$.home.players[0].line").value("GKP"))
			.andExpect(jsonPath("$.home.players[0].inPredicted").value(true))
			// dev-seed 행에는 grid 키가 없다 → null
			.andExpect(jsonPath("$.home.players[*].grid", everyItem(nullValue())))
			// actual에만 있는 두 명
			.andExpect(jsonPath("$.home.players[?(@.inPredicted == false)].webName", contains("Fontaine", "Mensah")))
			// predicted가 없는 팀은 inPredicted가 null
			.andExpect(jsonPath("$.away.kind").value("actual"))
			.andExpect(jsonPath("$.away.available", contains("actual")))
			.andExpect(jsonPath("$.away.hitCount").value(nullValue()))
			.andExpect(jsonPath("$.away.players[*].inPredicted", everyItem(nullValue())));
	}

	@Test
	void predictedOnlyAndNoLineups() throws Exception {
		call("/api/matches/990006/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home").value(nullValue()))
			.andExpect(jsonPath("$.away.kind").value("predicted"))
			.andExpect(jsonPath("$.away.method").value("rule-v1"))
			// dev-seed 예상 행은 formation이 NULL이다 (자리를 물려받지 못한 행과 같은 모양)
			.andExpect(jsonPath("$.away.formation").value(nullValue()))
			.andExpect(jsonPath("$.away.players[?(@.webName == 'Novak')].badge", contains("doubtful")))
			.andExpect(jsonPath("$.away.players[*].inPredicted", everyItem(nullValue())));
		// 경기는 있지만 라인업이 없으면 200에 양쪽 null
		call("/api/matches/990005/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home").value(nullValue()))
			.andExpect(jsonPath("$.away").value(nullValue()));
		call("/api/matches/999/lineups").andExpect(status().isNotFound());
	}

	@Test
	@Transactional
	void predictedFormationComesFromTheRowLikeOfficial() throws Exception {
		// 990008 홈(에버턴 62): 적재가 기준 경기 실제 라인업에서 물려받은 predicted의 formation은 그대로 (12-06), official도 그대로
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (990008, 62, 'predicted', '4-4-2',
				        '[{"player_id": 99701, "line": "FWD", "order": 1, "badge": null}]'::jsonb, 'rule-v1')
				""");
		call("/api/matches/990008/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.kind").value("predicted"))
			.andExpect(jsonPath("$.home.formation").value("4-4-2"));
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (990008, 62, 'official', '4-2-3-1',
				        '[{"player_id": 99701, "line": "FWD", "order": 1, "badge": null}]'::jsonb, 'api-football')
				""");
		call("/api/matches/990008/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.kind").value("official"))
			.andExpect(jsonPath("$.home.formation").value("4-2-3-1"))
			.andExpect(jsonPath("$.home.available", contains("predicted", "official")))
			.andExpect(jsonPath("$.home.players[0].inPredicted").value(true));
	}

	@Test
	@Transactional
	void predictedAndOfficialShowGridAndUnknownKeysAreIgnored() throws Exception {
		// 990008 홈(에버턴 62): predicted에 저장된 grid도 그대로 (12-06, 포메이션과 같은 규칙)
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (990008, 62, 'predicted', NULL,
				        '[{"player_id": 99701, "line": "FWD", "order": 1, "badge": null, "grid": "5:1"}]'::jsonb,
				        'rule-v1')
				""");
		call("/api/matches/990008/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.kind").value("predicted"))
			.andExpect(jsonPath("$.home.players[0].grid").value("5:1"));
		// official: grid는 그대로, grid가 없는 원소는 null, 모르는 키(number, name)가 있어도 200이고 응답에는 없다
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (990008, 62, 'official', '4-2-3-1',
				        '[{"player_id": 99701, "line": "FWD", "order": 1, "badge": null, "grid": "5:1",
				           "number": 9, "name": "Doyle"},
				          {"player_id": null, "line": "GKP", "order": 1, "badge": null}]'::jsonb, 'api-football')
				""");
		call("/api/matches/990008/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.kind").value("official"))
			.andExpect(jsonPath("$.home.players[0].line").value("GKP"))
			.andExpect(jsonPath("$.home.players[0].grid").value(nullValue()))
			// 매핑에 실패한 자리(id null)는 predicted가 있어도 inPredicted가 null, 매핑된 자리는 true·false
			.andExpect(jsonPath("$.home.players[0].id").value(nullValue()))
			.andExpect(jsonPath("$.home.players[0].inPredicted").value(nullValue()))
			.andExpect(jsonPath("$.home.players[1].inPredicted").value(true))
			.andExpect(jsonPath("$.home.players[1].webName").value("Doyle"))
			.andExpect(jsonPath("$.home.players[1].grid").value("5:1"))
			.andExpect(jsonPath("$.home.players[1].number").doesNotExist())
			.andExpect(jsonPath("$.home.players[1].name").doesNotExist());
	}

	@Test
	@Transactional
	void ruleV1RowsGoThroughThePredictedOfficialActualStages() throws Exception {
		// load_to_rds/predicted_lineups.py가 쓰는 모양(자리를 못 물려받은 행): grid null, pick 키(응답에는 내리지 않음),
		// d 선수는 badge doubtful
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (990008, 62, 'predicted', NULL,
				        '[{"player_id": 99601, "line": "MID", "order": 1, "badge": "doubtful", "grid": null, "pick": "filled"},
				          {"player_id": 99211, "line": "FWD", "order": 1, "badge": null, "grid": null, "pick": "kept"},
				          {"player_id": 99701, "line": "FWD", "order": 2, "badge": null, "grid": null, "pick": "kept"}]'::jsonb,
				        'rule-v1')
				""");
		call("/api/matches/990008/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.kind").value("predicted"))
			.andExpect(jsonPath("$.home.method").value("rule-v1"))
			.andExpect(jsonPath("$.home.hitCount").value(nullValue()))
			.andExpect(jsonPath("$.home.available", contains("predicted")))
			.andExpect(jsonPath("$.home.players[*].webName", contains("Hale", "Moss", "Doyle")))
			.andExpect(jsonPath("$.home.players[0].badge").value("doubtful"))
			.andExpect(jsonPath("$.home.players[0].pick").doesNotExist())
			.andExpect(jsonPath("$.home.players[*].inPredicted", everyItem(nullValue())));
		// 공식 선발: 적재 단계가 쓴 hit_count = inPredicted가 true인 자리 수 (매핑 실패 자리는 세지 않는다)
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method, hit_count)
				VALUES (990008, 62, 'official', '4-4-2',
				        '[{"player_id": null, "line": "GKP", "order": 1, "badge": null, "grid": "1:1"},
				          {"player_id": 99601, "line": "MID", "order": 1, "badge": null, "grid": "3:1"},
				          {"player_id": 99015, "line": "FWD", "order": 1, "badge": null, "grid": "4:1"},
				          {"player_id": 99701, "line": "FWD", "order": 2, "badge": null, "grid": "4:2"}]'::jsonb,
				        'api-football', 2)
				""");
		call("/api/matches/990008/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.kind").value("official"))
			.andExpect(jsonPath("$.home.hitCount").value(2))
			.andExpect(jsonPath("$.home.available", contains("predicted", "official")))
			.andExpect(jsonPath("$.home.players[*].inPredicted", contains(nullValue(), is(true), is(false), is(true))))
			.andExpect(jsonPath("$.home.players[?(@.inPredicted == true)]", hasSize(2)));
		// 실제 선발이 오면 그쪽이 우선이고 적중 수도 실제 행의 값
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method, hit_count)
				VALUES (990008, 62, 'actual', '4-4-2',
				        '[{"player_id": 99601, "line": "MID", "order": 1, "badge": null, "grid": "3:1"},
				          {"player_id": 99211, "line": "FWD", "order": 1, "badge": null, "grid": "4:1"},
				          {"player_id": 99701, "line": "FWD", "order": 2, "badge": null, "grid": "4:2"}]'::jsonb,
				        'api-football', 3)
				""");
		call("/api/matches/990008/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.kind").value("actual"))
			.andExpect(jsonPath("$.home.hitCount").value(3))
			.andExpect(jsonPath("$.home.available", contains("predicted", "official", "actual")))
			.andExpect(jsonPath("$.home.players[*].inPredicted", everyItem(is(true))));
	}

	@Test
	@Transactional
	void lineupPlayerMissingFromPlayersHasNullName() throws Exception {
		jdbc.update("""
				INSERT INTO lineups (match_id, team_id, kind, formation, players, method)
				VALUES (990007, 73, 'predicted', '4-3-3',
				        '[{"player_id": 99501, "line": "FWD", "order": 1, "badge": null},
				          {"player_id": 12345678, "line": "FWD", "order": 2, "badge": null}]'::jsonb, 'rule-v1')
				""");
		call("/api/matches/990007/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.players[0].webName").value("Kim"))
			.andExpect(jsonPath("$.home.players[1].id").value(12345678))
			.andExpect(jsonPath("$.home.players[1].webName").value(nullValue()))
			.andExpect(jsonPath("$.home.players[1].position").value(nullValue()));
	}

	// 3) GET /api/matches/{id}/players/{playerId}

	@Test
	void drawerRecentOnlyHasMatchesBeforeThatKickoff() throws Exception {
		// 990011(11-02) 기준: 그 뒤의 990012(11-04)와 990011 자신은 빠지고 990001(10-31)만
		call("/api/matches/990011/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.webName").value("Adams"))
			.andExpect(jsonPath("$.player.team.id").value(57))
			.andExpect(jsonPath("$.thisMatch.started").value(true))
			.andExpect(jsonPath("$.thisMatch.goals").value(2))
			.andExpect(jsonPath("$.thisMatch.xg").value(0.75))
			.andExpect(jsonPath("$.recent[*].matchId", contains(990001)));
		// 예정 경기 990006 기준: 지난 종료 경기 최신순, 그 경기 기록은 없음
		call("/api/matches/990006/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.thisMatch").value(nullValue()))
			.andExpect(jsonPath("$.recent[*].matchId", contains(990012, 990011, 990001)))
			.andExpect(jsonPath("$.recent[0].opponent.id").value(67))
			.andExpect(jsonPath("$.recent[0].homeAway").value("AWAY"))
			.andExpect(jsonPath("$.recent[0].homeScore").value(1))
			.andExpect(jsonPath("$.recent[1].homeAway").value("HOME"))
			.andExpect(jsonPath("$.recent[1].stats.goals").value(2));
	}

	@Test
	void drawerForSubstituteAndTransferredPlayer() throws Exception {
		call("/api/matches/990001/players/99011").andExpect(status().isOk())
			.andExpect(jsonPath("$.thisMatch.started").value(false))
			.andExpect(jsonPath("$.thisMatch.minutes").value(15));
		// Moss는 지금 맨유 소속이지만 그 경기에 리버풀로 뛰었다
		call("/api/matches/990002/players/99211").andExpect(status().isOk())
			.andExpect(jsonPath("$.player.team.id").value(66))
			.andExpect(jsonPath("$.thisMatch.started").value(true));
	}

	@Test
	void drawerNotFoundCases() throws Exception {
		call("/api/matches/999/players/99013").andExpect(status().isNotFound());
		call("/api/matches/990001/players/999").andExpect(status().isNotFound())
			.andExpect(jsonPath("$.detail").value("Player 999 not found"));
		// 그 경기 두 팀 소속이 아님
		call("/api/matches/990002/players/99013").andExpect(status().isNotFound())
			.andExpect(content().contentTypeCompatibleWith(PROBLEM))
			.andExpect(jsonPath("$.detail").value("Player 99013 is not in match 990002"));
	}

	// 4) POST /api/matches/{id}/vote

	@Test
	void voteAddsOneAndReturnsTotals() throws Exception {
		int home = currentHome();
		int draw = currentDraw();
		int away = currentAway();
		vote(990014, "{\"choice\":\"DRAW\"}").andExpect(status().isOk())
			.andExpect(jsonPath("$.home").value(home))
			.andExpect(jsonPath("$.draw").value(draw + 1))
			.andExpect(jsonPath("$.away").value(away))
			.andExpect(jsonPath("$.total").value(home + draw + 1 + away));
		assertThat(currentDraw()).isEqualTo(draw + 1);
	}

	@Test
	void voteRejectsBadChoiceUnknownMatchAndClosedMatches() throws Exception {
		vote(990014, "{\"choice\":\"WIN\"}").andExpect(status().isBadRequest())
			.andExpect(content().contentTypeCompatibleWith(PROBLEM))
			.andExpect(jsonPath("$.detail").value("choice must be one of HOME, DRAW, AWAY"));
		vote(990014, "{\"choice\":\"home\"}").andExpect(status().isBadRequest());
		vote(990014, "{}").andExpect(status().isBadRequest());
		vote(990014, "not json").andExpect(status().isBadRequest());
		vote(999, "{\"choice\":\"HOME\"}").andExpect(status().isNotFound());
		vote(990015, "{\"choice\":\"HOME\"}").andExpect(status().isConflict())
			.andExpect(content().contentTypeCompatibleWith(PROBLEM))
			.andExpect(jsonPath("$.detail").value("Voting is closed: match status is POSTPONED"));
		vote(990016, "{\"choice\":\"HOME\"}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("Voting is closed: kickoff has passed"));
		vote(990001, "{\"choice\":\"HOME\"}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("Voting is closed: match status is FINISHED"));
		// 거부된 투표는 집계를 바꾸지 않는다
		assertThat(jdbc.queryForObject("SELECT home FROM vote_counts WHERE match_id = 990001", Integer.class))
			.isEqualTo(12);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM vote_counts WHERE match_id IN (990015, 990016)",
				Integer.class))
			.isZero();
	}

	@Test
	void twentyConcurrentVotesAreAllCounted() throws Exception {
		int before = currentHome();
		int threads = 20;
		ExecutorService pool = Executors.newFixedThreadPool(threads);
		CountDownLatch start = new CountDownLatch(1);
		List<Future<VoteTotals>> results = new ArrayList<>();
		try {
			for (int i = 0; i < threads; i++) {
				Callable<VoteTotals> task = () -> {
					start.await();
					return votes.vote(990014, "HOME");
				};
				results.add(pool.submit(task));
			}
			start.countDown();
			List<Integer> seen = new ArrayList<>();
			for (Future<VoteTotals> f : results) {
				seen.add(f.get().home());
			}
			// 각 요청이 서로 다른 값을 돌려받았다면 증가가 하나도 겹치지 않은 것
			assertThat(seen).doesNotHaveDuplicates().hasSize(threads);
		}
		finally {
			pool.shutdown();
		}
		assertThat(currentHome()).isEqualTo(before + threads);
	}

	private int currentHome() {
		return column("home");
	}

	private int currentDraw() {
		return column("draw");
	}

	private int currentAway() {
		return column("away");
	}

	private int column(String name) {
		List<Integer> rows = jdbc.queryForList("SELECT " + name + " FROM vote_counts WHERE match_id = 990014",
				Integer.class);
		return rows.isEmpty() ? 0 : rows.get(0);
	}

	// 5) GET /api/predictions/accuracy (화면 모델 = 기준선)

	@Test
	void accuracyWithBaselineAsScreenModel() throws Exception {
		// 대상: 킥오프 전 elo 예측이 있는 종료 경기 6개 (990002의 elo는 킥오프 뒤라 빠짐). 적중 990001·990004·990011·990013
		// Log Loss = (-ln .55 - ln .27 - ln .50 - ln .62 - ln .28 - ln .48) / 6
		double logLoss = -(Math.log(0.55) + Math.log(0.27) + Math.log(0.50) + Math.log(0.62) + Math.log(0.28)
				+ Math.log(0.48)) / 6;
		call("/api/predictions/accuracy").andExpect(status().isOk())
			.andExpect(jsonPath("$.modelVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.baselineVersion").value("elo-baseline-v1"))
			.andExpect(jsonPath("$.season").value(2026))
			.andExpect(jsonPath("$.accuracy.matchCount").value(6))
			.andExpect(jsonPath("$.accuracy.hits").value(4))
			.andExpect(jsonPath("$.accuracy.rate", closeTo(4.0 / 6, 1e-12)))
			.andExpect(jsonPath("$.logLoss.model", closeTo(logLoss, 1e-12)))
			.andExpect(jsonPath("$.logLoss.baseline", closeTo(logLoss, 1e-12)))
			// 기준선과 자기 자신의 비교는 의미가 없어 null
			.andExpect(jsonPath("$.logLoss.betterThanBaseline").value(nullValue()))
			// AI vs 팬: 990001(AI 적중·팬 적중), 990003(둘 다 비적중). 990004 동률·990011 0표·990002 무효 예측은 빠짐
			.andExpect(jsonPath("$.vsFans.matchCount").value(2))
			.andExpect(jsonPath("$.vsFans.aiHits").value(1))
			.andExpect(jsonPath("$.vsFans.aiRate").value(0.5))
			.andExpect(jsonPath("$.vsFans.fanHits").value(1))
			.andExpect(jsonPath("$.vsFans.fanRate").value(0.5));
		assertThat(logLoss).isCloseTo(0.8475480255225692, org.assertj.core.data.Offset.offset(1e-12));
	}

	// 킥오프 경계: predicted_at == kickoff_at은 킥오프 전이 아니므로 인정하지 않는다 (기획서 5절 predicted_at < kickoff_at)

	@Test
	@Transactional
	void predictionComputedExactlyAtKickoffIsNotCounted() throws Exception {
		// 990902: 킥오프와 같은 시각에 계산 → 무효. 990903: 1초 전에 계산 → 유효. 둘 다 홈승이고 elo도 홈승 예측(적중)
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
				VALUES (990902, 2026, 9, '2026-10-25T14:00:00Z', 61, 62, 'FINISHED', 1, 0),
				       (990903, 2026, 9, '2026-10-25T16:30:00Z', 66, 73, 'FINISHED', 2, 0)
				""");
		jdbc.update("""
				INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at)
				VALUES (990902, 'elo-baseline-v1', 0.5000, 0.3000, 0.2000, '2026-10-25T14:00:00Z'),
				       (990903, 'elo-baseline-v1', 0.5000, 0.3000, 0.2000, '2026-10-25T16:29:59Z')
				""");
		// 표시용 예측
		call("/api/matches/990902").andExpect(status().isOk())
			.andExpect(jsonPath("$.match.prediction").value(nullValue()))
			.andExpect(jsonPath("$.result.aiPick").value(nullValue()));
		call("/api/matches/990903").andExpect(status().isOk())
			.andExpect(jsonPath("$.match.prediction.predictedAt").value("2026-10-25T16:29:59Z"))
			.andExpect(jsonPath("$.result.aiHit").value(true));
		call("/api/matches?matchday=9").andExpect(status().isOk())
			.andExpect(jsonPath("$.items[*].id", contains(990902, 990903)))
			.andExpect(jsonPath("$.items[0].prediction").value(nullValue()))
			.andExpect(jsonPath("$.items[1].prediction.modelVersion").value("elo-baseline-v1"));
		// accuracy: 시드 6경기(적중 4) + 990903만 더해져 7경기(적중 5). 990902까지 들어가면 8경기(적중 6)
		call("/api/predictions/accuracy").andExpect(status().isOk())
			.andExpect(jsonPath("$.accuracy.matchCount").value(7))
			.andExpect(jsonPath("$.accuracy.hits").value(5));
	}

}
