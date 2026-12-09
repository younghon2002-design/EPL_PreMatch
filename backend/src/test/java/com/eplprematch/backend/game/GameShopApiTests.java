package com.eplprematch.backend.game;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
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

/** 치장(꾸미기 상점)·장착 (C2, C1과 같은 모양·문구). 목록은 12-09 팀원 시안 shopItems.js와 같다 */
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
			.andExpect(jsonPath("$.items", hasSize(37)))
			.andExpect(jsonPath("$.items[0].id").value("f-silver"))
			.andExpect(jsonPath("$.items[0].category").value("frame"))
			.andExpect(jsonPath("$.items[0].name").value("실버 링"))
			.andExpect(jsonPath("$.items[0].price").value(1500))
			.andExpect(jsonPath("$.items[0].color").value("#C3CAD5"))
			.andExpect(jsonPath("$.items[0].shape").value(nullValue()))
			.andExpect(jsonPath("$.items[0].tag").value(nullValue()))
			.andExpect(jsonPath("$.items[0].achievement").value(nullValue()))
			.andExpect(jsonPath("$.items[0].owned").value(false))
			.andExpect(jsonPath("$.items[0].equipped").value(false))
			.andExpect(jsonPath("$.items[5].id").value("f-season"))
			.andExpect(jsonPath("$.items[5].name").value("시즌 링"))
			.andExpect(jsonPath("$.items[5].tag").value("시즌 한정"))
			// 업적 아이템: 가격 없음 + 조건 문구 (아직 지급하지 않는다)
			.andExpect(jsonPath("$.items[7].id").value("f-roundwin"))
			.andExpect(jsonPath("$.items[7].price").value(nullValue()))
			.andExpect(jsonPath("$.items[7].achievement").value("라운드 전부 적중"))
			.andExpect(jsonPath("$.items[8].name").value("방패"))
			.andExpect(jsonPath("$.items[8].shape").value("shield"))
			.andExpect(jsonPath("$.items[15].id").value("e-trophy"))
			.andExpect(jsonPath("$.items[15].achievement").value("10경기 연속 적중"))
			.andExpect(jsonPath("$.items[18].id").value("t-analyst"))
			.andExpect(jsonPath("$.items[18].color").value(nullValue()))
			.andExpect(jsonPath("$.items[32].id").value("b-grass"))
			.andExpect(jsonPath("$.items[32].category").value("bg"))
			.andExpect(jsonPath("$.items[32].price").value(2500))
			.andExpect(jsonPath("$.items[32].color").value("#2A7444"))
			.andExpect(jsonPath("$.items[36].id").value("b-galaxy"))
			// 12-09에 목록에서 빠졌다
			.andExpect(jsonPath("$.items[*].id", not(hasItem("e-hex"))))
			.andExpect(jsonPath("$.items[*].id", not(hasItem("t-over"))));
	}

	@Test
	void buyingTakesPointsAndPutsTheItemOn() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "쇼핑");
		GameApi.topUp(jdbc, "쇼핑", 5000);
		buy(a, "f-silver").andExpect(status().isOk()).andExpect(content().json(
				"{\"balance\":4500,\"owned\":[\"f-silver\"],\"equipped\":{\"frame\":\"f-silver\",\"emblem\":null,\"title\":null,\"name\":null,\"bg\":null}}",
				JsonCompareMode.STRICT));
		buy(a, "f-blue").andExpect(jsonPath("$.balance").value(1500))
			.andExpect(jsonPath("$.owned[1]").value("f-blue"))
			.andExpect(jsonPath("$.equipped.frame").value("f-blue"));
		mvc.perform(GameApi.as(get("/api/shop"), a.cookie())).andExpect(jsonPath("$.balance").value(1500))
			.andExpect(jsonPath("$.items[0].owned").value(true)).andExpect(jsonPath("$.items[0].equipped").value(false))
			.andExpect(jsonPath("$.items[2].id").value("f-blue"))
			.andExpect(jsonPath("$.items[2].owned").value(true)).andExpect(jsonPath("$.items[2].equipped").value(true));
		// me.equipped에는 아이템 객체가 들어간다
		mvc.perform(GameApi.as(get("/api/profile"), a.cookie())).andExpect(jsonPath("$.equipped.frame.id").value("f-blue"))
			.andExpect(jsonPath("$.equipped.frame.name").value("블루 링"))
			.andExpect(jsonPath("$.equipped.frame.color").value("#6E9BF2"))
			.andExpect(jsonPath("$.equipped.emblem").value(nullValue()));
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.history[0].type").value("shop"))
			.andExpect(jsonPath("$.history[0].text").value("치장 · 블루 링 구매"))
			.andExpect(jsonPath("$.history[0].delta").value(-3000));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void aBackgroundIsBoughtAndWornLikeAnyOtherCategory() throws Exception {
		// 12-09 새 분류 bg(프로필 배경): 사면 장착, me.equipped.bg는 아이템 객체(프론트는 id·color로 그린다)
		GameApi.Created a = GameApi.create(mvc, "배경");
		GameApi.topUp(jdbc, "배경", 2000);
		buy(a, "b-grass").andExpect(status().isOk()).andExpect(content().json(
				"{\"balance\":500,\"owned\":[\"b-grass\"],\"equipped\":{\"frame\":null,\"emblem\":null,\"title\":null,\"name\":null,\"bg\":\"b-grass\"}}",
				JsonCompareMode.STRICT));
		mvc.perform(GameApi.as(get("/api/profile"), a.cookie())).andExpect(jsonPath("$.equipped.bg.id").value("b-grass"))
			.andExpect(jsonPath("$.equipped.bg.category").value("bg"))
			.andExpect(jsonPath("$.equipped.bg.name").value("잔디"))
			.andExpect(jsonPath("$.equipped.bg.color").value("#2A7444"));
		mvc.perform(GameApi.as(get("/api/shop"), a.cookie())).andExpect(jsonPath("$.items[32].owned").value(true))
			.andExpect(jsonPath("$.items[32].equipped").value(true));
		equip(a, "{\"category\":\"bg\",\"itemId\":null}").andExpect(status().isOk())
			.andExpect(jsonPath("$.equipped.bg").value(nullValue()));
		mvc.perform(GameApi.as(get("/api/profile"), a.cookie())).andExpect(jsonPath("$.equipped.bg").value(nullValue()));
		equip(a, "{\"category\":\"bg\",\"itemId\":\"b-grass\"}").andExpect(status().isOk())
			.andExpect(jsonPath("$.equipped.bg").value("b-grass"));
		// 다른 분류 칸에는 못 낀다
		equip(a, "{\"category\":\"frame\",\"itemId\":\"b-grass\"}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("item: not owned"));
		assertThat(jdbc.queryForObject("SELECT category FROM game_owned_items", String.class)).isEqualTo("bg");
		// 거래 내역 문구는 C1과 같다: 배경은 '배경' 꼬리
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie())).andExpect(jsonPath("$.history[0].type").value("shop"))
			.andExpect(jsonPath("$.history[0].text").value("치장 · 잔디 배경 구매"))
			.andExpect(jsonPath("$.history[0].delta").value(-2500));
		GameApi.assertLedgerMatchesBalance(jdbc);
	}

	@Test
	void purchaseErrorsInTheC1Order() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "안돼요");
		GameApi.topUp(jdbc, "안돼요", 1000);
		buy(a, "no-such").andExpect(status().isNotFound()).andExpect(jsonPath("$.detail").value("item not found"));
		// 12-09에 목록에서 빠진 아이템은 없는 아이템과 같다
		buy(a, "e-hex").andExpect(status().isNotFound()).andExpect(jsonPath("$.detail").value("item not found"));
		buy(a, "t-over").andExpect(status().isNotFound()).andExpect(jsonPath("$.detail").value("item not found"));
		for (String achievement : List.of("f-roundwin", "e-trophy", "e-first", "e-modelwin", "t-heart", "t-attend", "t-multi")) {
			buy(a, achievement).andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("item: achievement only"));
		}
		buy(a, "n-blue").andExpect(status().isOk());
		buy(a, "n-blue").andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("item: already owned"));
		buy(a, "e-crown").andExpect(status().isConflict()).andExpect(jsonPath("$.detail").value("balance: insufficient"));
		mvc.perform(post("/api/shop/f-blue/purchase")).andExpect(status().isUnauthorized());
		mvc.perform(GameApi.as(post("/api/shop/f-blue/purchase"), a.cookie()).header("Origin", "http://evil.example"))
			.andExpect(status().isForbidden());
		assertThat(jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class)).isEqualTo(1000);
	}

	@Test
	void equipAndTakeOff() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "장착");
		GameApi.topUp(jdbc, "장착", 2000);
		buy(a, "f-silver");
		buy(a, "e-shield");
		// 거래 내역 문구는 C1과 같다: 휘장은 '휘장' 꼬리, 그 밖은 이름 그대로
		mvc.perform(GameApi.as(get("/api/me/wallet"), a.cookie()))
			.andExpect(jsonPath("$.history[0].text").value("치장 · 방패 휘장 구매"))
			.andExpect(jsonPath("$.history[1].text").value("치장 · 실버 링 구매"));
		equip(a,"{\"category\":\"frame\",\"itemId\":null}").andExpect(status().isOk()).andExpect(content().json(
				"{\"equipped\":{\"frame\":null,\"emblem\":\"e-shield\",\"title\":null,\"name\":null,\"bg\":null}}", JsonCompareMode.STRICT));
		equip(a, "{\"category\":\"frame\",\"itemId\":\"f-silver\"}").andExpect(jsonPath("$.equipped.frame").value("f-silver"));
		// 프로필 배경(bg, 12-09)도 분류다: 벗기는 늘 된다
		equip(a, "{\"category\":\"bg\",\"itemId\":null}").andExpect(status().isOk())
			.andExpect(jsonPath("$.equipped.bg").value(nullValue()));
		equip(a, "{\"category\":\"hat\",\"itemId\":\"f-silver\"}").andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.detail").value("category: invalid"));
		equip(a, "{\"category\":\"frame\",\"itemId\":\"f-gold\"}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("item: not owned"));
		equip(a, "{\"category\":\"emblem\",\"itemId\":\"f-silver\"}").andExpect(status().isConflict());
		equip(a, "{\"category\":\"emblem\",\"itemId\":\"e-hex\"}").andExpect(status().isConflict())
			.andExpect(jsonPath("$.detail").value("item: not owned"));
		mvc.perform(put("/api/me/equipped").contentType(MediaType.APPLICATION_JSON).content("{}"))
			.andExpect(status().isUnauthorized());
	}

	@Test
	void buyingAtOnceNeverGoesBelowZeroOrBuysTwice() throws Exception {
		GameApi.Created a = GameApi.create(mvc, "동시구매");
		// 1,000P로 1,000P + 1,000P를 동시에 → 하나만
		List<Integer> statuses = concurrently(List.of("n-blue", "n-mint", "n-blue", "n-mint", "n-blue", "n-mint"), a);
		assertThat(statuses.stream().filter((s) -> s == 200).count()).isEqualTo(1);
		assertThat(statuses).containsOnly(200, 409);
		int balance = jdbc.queryForObject("SELECT balance FROM game_profiles", Integer.class);
		assertThat(balance).isZero().isEqualTo(jdbc.queryForObject("SELECT sum(delta) FROM game_ledger", Integer.class));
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
