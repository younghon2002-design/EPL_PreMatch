package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.everyItem;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.util.Arrays;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

import com.eplprematch.backend.player.RatingQuery;

/**
 * V17 API-Football 선수 평점: 라인업 rating, 선수 페이지 matchLog rating·seasonStats averageRating·ratedMatches, 서랍 recent
 * rating. 데이터는 dev-seed.sql의 match_player_ratings (Adams 910013, Carter 910008만 짝이 있다)
 */
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class PlayerRatingApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private RatingQuery ratings;

	private ResultActions call(String url) throws Exception {
		return mvc.perform(get(url));
	}

	@Test
	void lineupShowsTheRatingOfPlayersWithAnApiFootballLink() throws Exception {
		call("/api/matches/990001/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.home.players[?(@.id == 99013)].rating", contains(8.1)))
			.andExpect(jsonPath("$.home.players[?(@.id == 99008)].rating", contains(7.65)))
			// 짝(apifootball_id)이 없는 선수는 평점 행이 있어도 찾지 않는다 (사진과 같은 규칙)
			.andExpect(jsonPath("$.home.players[?(@.id == 99001)].rating", contains(nullValue())))
			.andExpect(jsonPath("$.away.players[*].rating", everyItem(nullValue())));
	}

	@Test
	void lineupBeforeKickoffHasNoRatings() throws Exception {
		call("/api/matches/990006/lineups").andExpect(status().isOk())
			.andExpect(jsonPath("$.away.players[*].rating", everyItem(nullValue())));
	}

	@Test
	void playerPageHasMatchRatingsAndTheSeasonAverage() throws Exception {
		call("/api/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.matchLog[*].matchId", contains(990001, 990011, 990012)))
			.andExpect(jsonPath("$.matchLog[*].rating", contains(8.1, 8.9, 6.55)))
			.andExpect(jsonPath("$.seasonStats.averageRating").value(7.85))
			.andExpect(jsonPath("$.seasonStats.ratedMatches").value(3));
	}

	@Test
	void aMatchWithoutARatingIsLeftOutOfTheAverage() throws Exception {
		// 7.65와 7.20의 평균 7.425 → 7.43 (HALF_UP). 990011은 뛰었지만 평점이 없다
		call("/api/players/99008").andExpect(status().isOk())
			.andExpect(jsonPath("$.matchLog[*].rating", contains(7.65, null, 7.2)))
			.andExpect(jsonPath("$.seasonStats.averageRating").value(7.43))
			.andExpect(jsonPath("$.seasonStats.ratedMatches").value(2));
	}

	@Test
	void aPlayerWithoutALinkHasNoRatings() throws Exception {
		call("/api/players/99001").andExpect(status().isOk())
			.andExpect(jsonPath("$.matchLog[*].rating", everyItem(nullValue())))
			.andExpect(jsonPath("$.seasonStats.averageRating").value(nullValue()))
			.andExpect(jsonPath("$.seasonStats.ratedMatches").value(0));
	}

	@Test
	void drawerRecentMatchesCarryTheRating() throws Exception {
		call("/api/matches/990006/players/99013").andExpect(status().isOk())
			.andExpect(jsonPath("$.recent[?(@.matchId == 990011)].rating", contains(8.9)));
	}

	@Test
	void onlyRowsOfTheNewestRawPerTeamAreRead() {
		// 920002는 990012 아스널의 더 옛 원본에만 있던 행이다 (뷰 current_match_player_ratings)
		assertThat(ratings.forMatch(990012)).containsOnlyKeys(910013, 910008);
		assertThat(ratings.forMatch(990011)).containsEntry(910008, null);
		assertThat(ratings.forPlayer(null)).isEmpty();
	}

	@Test
	void averageIgnoresNullsAndRoundsHalfUp() {
		assertThat(RatingQuery.average(Arrays.asList(new BigDecimal("6.85"), null, new BigDecimal("6.86"))))
			.isEqualByComparingTo("6.86");
		assertThat(RatingQuery.average(Arrays.asList((BigDecimal) null))).isNull();
		assertThat(RatingQuery.average(List.of())).isNull();
	}

}
