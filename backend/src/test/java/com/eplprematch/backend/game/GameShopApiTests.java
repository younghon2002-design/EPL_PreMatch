package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

/** 꾸미기 상점·장착 (C2, C1과 같은 모양·문구) */
@GameTest
class GameShopApiTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private JdbcTemplate jdbc;

	@BeforeEach
	void reset() {
		GameApi.reset(jdbc);
	}

	private ResultActions buy(GameApi.Created a, String itemId) throws Exception {
		return mvc.perform(GameApi.as(post("/api/shop/" + itemId + "/purchase"), a.cookie()));
	}

	private ResultActions equip(GameApi.Created a, String body) throws Exception {
		return mvc.perform(GameApi.as(put("/api/me/equipped"), a.cookie()).contentType(MediaType.APPLICATION_JSON).content(body));
	}

	@Test
	void anyoneCanSeeTheShopWithAllKeys() throws Exception {
		mvc.perform(get("/api/shop")).andExpect(status().isOk())
			.andExpect(jsonPath("$.balance").value(nullValue()))
			.andExpect(jsonPath("$.items", hasSize(19)))
			.andExpect(jsonPath("$.items[0].id").value("f-silver"))
			.andExpect(jsonPath("$.items[0].category").value("frame"))
			.andExpect(jsonPath("$.items[0].name").value("실버 링"))
			.andExpect(jsonPath("$.items[0].price").value(300))
			.andExpect(jsonPath("$.items[0].color").value("#C3CAD5"))
			.andExpect(jsonPath("$.items[0].shape").value(nullValue()))
			.andExpect(jsonPath("$.items[0].tag").value(nullValue()))
			.andExpect(jsonPath("$.items[0].achievement").value(nullValue()))
			.andExpect(jsonPath("$.items[0].owned").value(false))
			.andExpect(jsonPath("$.items[0].equipped").value(false))
			.andExpect(jsonPath("$.items[4].tag").value("시즌 한정"))
			.andExpect(jsonPath("$.items[5].shape").value("hex"))
			.andExpect(jsonPath("$.items[10].id").value("e-trophy"))
			.andExpect(jsonPath("$.items[10].price").value(nullValue()))
			.andExpect(jsonPath("$.items[10].achievement").value("10경기 연속 적중"))
			.andExpect(jsonPath("$.items[13].color").value(nullValue()));
	}

	@Test
	void buyingTakesPointsAndPutsTheItemOn() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "쇼핑");
		buy(a, "f-silver").andExpect(status().isOk()).andExpect(content().json(
				"{\"balance\":700,\"owned\":[\"f-silver\"],\"equipped\":{\"frame\":\"f-silver\",\"emblem\":null,\"title\":null,\"name\":null,\"bg\":null}}",
				JsonCompareMode.STRICT));
		buy(a, "f-blue").andExpect(jsonPath("$.balance").value(200))
			.andExpect(jsonPath("$.owned[1]").value("f-blue"))
			.andExpect(jsonPath("$.equipped.frame").value("f-blue"));
		mvc.perform(GameApi.as(get("/api/shop"), a.cookie())).andExpect(jsonPath("$.balance").value(200))
			.andExpect(jsonPath("$.items[0].owned").value(true)).andExpect(jsonPath("$.items[0].equipped").value(false))
			.andExpect(jsonPath("$.items[1].owned").value(true)).andExpect(jsonPath("$.items[1].equipped").value(true));
		// me.equipped에는 아이템 객체가 들어간다
		mvc.perform(GameApi.as(get("/api/profile"), a.cookie())).andExpect(jsonPath("$.equipped.frame.id").value("f-blue"))
			.andExpect(jsonPath("$.equipped.frame.name").value("블루 링"))
			.andExpect(jsonPath("$.equipped.frame.color").value("#6E9BF2"))
			.andExpect(jsonPath("$.equipped.emblem").value(nullValue()));
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.history[0].type").value("shop"))
			.andExpect(jsonPath("$.history[0].text").value("꾸미기 상점 · 블루 링 구매"))
			.andExpect(jsonPath("$.history[0].delta").value(-500));
	}

	@Test
	void purchaseErrorsInTheC1Order() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "안돼요");
		buy(a, "no-such").andExpect(status().isNotFound()).andExpect(jsonPath("$.detail").value("item not found"));
		buy(a, "e-trophy").andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("item: achievement only"));
		buy(a, "t-attend").andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("item: achievement only"));
		buy(a, "f-gold").andExpect(status().isOk());
		buy(a, "f-gold").andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("item: already owned"));
		buy(a, "e-crown").andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("balance: insufficient"));
		mvc.perform(post("/api/shop/f-blue/purchase")).andExpect(status().isUnauthorized());
		mvc.perform(GameApi.as(post("/api/shop/f-blue/purchase"), a.cookie()).header("Origin", "http://evil.example"))
			.andExpect(status().isForbidden());
		assertThat(jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class)).isEqualTo(200);
	}

	@Test
	void equipAndTakeOff() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "장착");
		buy(a, "f-silver");
		buy(a, "e-hex");
		equip(a, "{\"category\":\"frame\",\"itemId\":null}").andExpect(status().isOk()).andExpect(content().json(
				"{\"equipped\":{\"frame\":null,\"emblem\":\"e-hex\",\"title\":null,\"name\":null,\"bg\":null}}", JsonCompareMode.STRICT));
		equip(a, "{\"category\":\"frame\",\"itemId\":\"f-silver\"}").andExpect(jsonPath("$.equipped.frame").value("f-silver"));
		// 프로필 배경(bg, 12-09)도 분류다: 벗기는 늘 된다
		equip(a, "{\"category\":\"bg\",\"itemId\":null}").andExpect(status().isOk())
			.andExpect(jsonPath("$.equipped.bg").value(nullValue()));
		equip(a, "{\"category\":\"hat\",\"itemId\":\"f-silver\"}").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("category: invalid"));
		equip(a, "{\"category\":\"frame\",\"itemId\":\"f-gold\"}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("item: not owned"));
		equip(a, "{\"category\":\"emblem\",\"itemId\":\"f-silver\"}").andExpect(status().isConflict());
		mvc.perform(put("/api/me/equipped").contentType(MediaType.APPLICATION_JSON).content("{}"))
			.andExpect(status().isUnauthorized());
	}

	@Test
	void buyingAtOnceNeverGoesBelowZeroOrBuysTwice() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "동시구매");
		// 1,000P로 800P + 600P를 동시에 → 하나만
		List<Integer> statuses = concurrently(List.of("f-gold", "e-bolt", "f-gold", "e-bolt", "f-gold", "e-bolt"), a);
		assertThat(statuses.stream().filter((s) -> s == 200).count()).isEqualTo(1);
		assertThat(statuses).containsOnly(200, 409);
		int balance = jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class);
		assertThat(balance).isIn(200, 400).isEqualTo(jdbc.queryForObject("SELECT sum(delta) FROM game_ledger", Integer.class));
		assertThat(jdbc.queryForObject("SELECT count(*) FROM game_owned_items", Integer.class)).isOne();
	}

	private List<Integer> concurrently(List<String> itemIds, GameApi.Created a) throws Exception {
		ExecutorService pool = Executors.newFixedThreadPool(itemIds.size());
		CountDownLatch start = new CountDownLatch(1);
		List<Future<Integer>> results = new ArrayList<>();
		for (String id : itemIds) {
			results.add(pool.submit(() -> {
				start.await();
				return mvc.perform(post("/api/shop/" + id + "/purchase").cookie(a.cookie())).andReturn().getResponse()
					.getStatus();
			}));
		}
		start.countDown();
		List<Integer> out = new ArrayList<>();
		for (Future<Integer> f : results) {
			out.add(f.get());
		}
		pool.shutdown();
		return out;
	}

}
