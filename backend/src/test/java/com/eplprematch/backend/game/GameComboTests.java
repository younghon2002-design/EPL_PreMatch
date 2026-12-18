package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.util.List;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

/**
 * 조합(폴더) 예측 (V21, 12-19): {combo: true}로 새 경기 2개 이상을 함께 저장하면 참여 포인트는 한 번, 배수는 곱.
 * 모두 맞혀야 지급, 하나라도 틀리면 빗나감. 시드 배수: 990005 HOME 3.07, 990006 DRAW 3.53 → 조합 10.83
 */
@GameTest
class GameComboTests {

	private static final String COMBO = "{\"990005\":{\"choice\":\"HOME\",\"stake\":100},"
			+ "\"990006\":{\"choice\":\"DRAW\",\"stake\":100}}";

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	@AfterEach
	void restoreSeed() {
		jdbc.update("UPDATE matches SET status = 'TIMED', home_score = NULL, away_score = NULL "
				+ "WHERE match_id IN (990005, 990006, 990007, 990008)");
		GameApi.reset(jdbc);
	}

	private ResultActions save(GameApi.Created a, String picks, boolean combo) throws Exception {
		return mvc.perform(GameApi.as(put("/api/game/picks"), a.cookie()).contentType(MediaType.APPLICATION_JSON)
			.content("{\"picks\":" + picks + (combo ? ",\"combo\":true" : "") + "}"));
	}

	private void finish(int matchId, int home, int away) {
		jdbc.update("UPDATE matches SET status = 'FINISHED', home_score = ?, away_score = ? WHERE match_id = ?", home, away,
				matchId);
	}

	private ResultActions wallet(GameApi.Created a) throws Exception {
		return mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(status().isOk());
	}

	@Test
	void multipliersAreMultipliedAndTheStakeIsTakenOnce() {
		assertThat(PickService.comboMultiplier(List.of(new BigDecimal("3.07"), new BigDecimal("3.53"))))
			.isEqualByComparingTo("10.83");
		assertThat(PickService.comboMultiplier(List.of(new BigDecimal("95.00"), new BigDecimal("95.00"),
				new BigDecimal("95.00")))).isEqualByComparingTo("40000.00");
	}

	@Test
	void aComboTakesTheStakeOnce() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "조합");
		save(a, COMBO, true).andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(900))
			.andExpect(jsonPath("$.picks['990005'].multiplier").value(3.07))
			.andExpect(jsonPath("$.picks['990005'].comboMultiplier").value(10.83))
			.andExpect(jsonPath("$.picks['990006'].comboMultiplier").value(10.83))
			.andExpect(jsonPath("$.picks['990005'].comboStatus").value("pending"));
		wallet(a).andExpect(jsonPath("$.inPlay").value(100)).andExpect(jsonPath("$.potential").value(1083))
			.andExpect(jsonPath("$.history[0].type").value("pick"))
			.andExpect(jsonPath("$.history[0].text").value("조합 예측 · 브라이턴 vs 리버풀 외 1경기 (×10.83)"))
			.andExpect(jsonPath("$.history[0].delta").value(-100));
		assertThat(jdbc.queryForObject("SELECT count(DISTINCT combo_id) FROM game_picks", Integer.class)).isEqualTo(1);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void everyPickMustHitToBePaid() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "조합적중");
		save(a, COMBO, true).andExpect(status().isOk());
		finish(990005, 2, 1);
		wallet(a).andExpect(jsonPath("$.balance").value(900)).andExpect(jsonPath("$.inPlay").value(100));
		finish(990006, 1, 1);
		wallet(a).andExpect(jsonPath("$.balance").value(1983))
			.andExpect(jsonPath("$.inPlay").value(0))
			.andExpect(jsonPath("$.profit").value(983))
			.andExpect(jsonPath("$.history[0].type").value("win"))
			.andExpect(jsonPath("$.history[0].text").value("조합 적중 · 2경기 (100P × 10.83)"))
			.andExpect(jsonPath("$.history[0].delta").value(1083));
		assertThat(jdbc.queryForObject("SELECT status || ' ' || payout FROM game_combos", String.class))
			.isEqualTo("won 1083");
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void oneMissEndsTheComboAtOnce() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "조합빗나감");
		save(a, COMBO, true).andExpect(status().isOk());
		finish(990005, 0, 1);
		wallet(a).andExpect(jsonPath("$.balance").value(900))
			.andExpect(jsonPath("$.inPlay").value(0))
			.andExpect(jsonPath("$.profit").value(-100))
			.andExpect(jsonPath("$.history[0].type").value("miss"))
			.andExpect(jsonPath("$.history[0].text").value("조합 빗나감 · 2경기 (참여 100P)"));
		// 남은 경기가 맞아도 더 받지 않는다 (그 경기 상태만 정해진다)
		finish(990006, 1, 1);
		wallet(a).andExpect(jsonPath("$.balance").value(900)).andExpect(jsonPath("$.profit").value(-100));
		assertThat(jdbc.queryForList("SELECT status FROM game_picks ORDER BY match_id", String.class))
			.containsExactly("lost", "won");
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_ledger WHERE type IN ('win', 'miss')", Integer.class))
			.isEqualTo(1);
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aPostponedPickLeavesTheComboAndTheRestIsRepriced() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "조합연기");
		save(a, COMBO, true).andExpect(status().isOk());
		jdbc.update("UPDATE matches SET status = 'POSTPONED' WHERE match_id = 990005");
		wallet(a).andExpect(jsonPath("$.balance").value(900)).andExpect(jsonPath("$.potential").value(353));
		assertThat(jdbc.queryForObject("SELECT multiplier FROM game_combos", BigDecimal.class)).isEqualByComparingTo("3.53");
		finish(990006, 0, 0);
		wallet(a).andExpect(jsonPath("$.balance").value(1253)).andExpect(jsonPath("$.profit").value(253));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aComboWithEveryPickVoidedIsRefunded() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "조합무효");
		save(a, COMBO, true).andExpect(status().isOk());
		jdbc.update("UPDATE matches SET status = 'POSTPONED' WHERE match_id IN (990005, 990006)");
		wallet(a).andExpect(jsonPath("$.balance").value(1000))
			.andExpect(jsonPath("$.inPlay").value(0))
			.andExpect(jsonPath("$.profit").value(0))
			.andExpect(jsonPath("$.history[0].type").value("refund"))
			.andExpect(jsonPath("$.history[0].text").value("조합 경기 모두 무효 · 참여 포인트 반환"));
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_combos", Integer.class)).isZero();
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void comboPicksCannotChangeButTheSameRequestPasses() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "조합잠금");
		save(a, COMBO, true).andExpect(status().isOk());
		save(a, COMBO, true).andExpect(status().isOk()).andExpect(jsonPath("$.balance").value(900));
		save(a, "{\"990005\":{\"choice\":\"AWAY\",\"stake\":100}}", false).andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("match 990005: in combo"));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aComboNeedsOneStakeAndOnlyNewPicks() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "조합규칙");
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100},\"990006\":{\"choice\":\"DRAW\",\"stake\":50}}", true)
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("combo: every pick needs the same stake"));
		save(a, "{\"990005\":{\"choice\":\"HOME\",\"stake\":100}}", false).andExpect(status().isOk());
		save(a, "{\"990005\":{\"choice\":\"AWAY\",\"stake\":100},\"990006\":{\"choice\":\"DRAW\",\"stake\":100}}", true)
			.andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("combo: only new picks"));
		// 한 경기만 보내면 combo가 있어도 따로 계산하는 예측이다
		save(a, "{\"990007\":{\"choice\":\"HOME\",\"stake\":100}}", true).andExpect(status().isOk())
			.andExpect(jsonPath("$.picks['990007'].combo").doesNotExist());
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

}
