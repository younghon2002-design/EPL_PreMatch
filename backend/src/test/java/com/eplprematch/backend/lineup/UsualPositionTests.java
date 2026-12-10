package com.eplprematch.backend.lineup;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.Test;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import com.eplprematch.backend.lineup.UsualPosition.Slot;
import com.eplprematch.backend.lineup.UsualPosition.Spot;
import com.eplprematch.backend.lineup.UsualPosition.Usual;

/**
 * 평소 자리 순수 함수. golden(bestxi/usual-position-golden.json)은 lambdas/load_to_rds/lineup_grid.py의
 * resolve·normalize·usual_positions로 만든 값이라, 두 구현이 같은 결과를 내는지 본다.
 */
class UsualPositionTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	@Test
	void matchesLineupGridGolden() throws IOException {
		JsonNode golden;
		try (InputStream in = getClass().getResourceAsStream("/bestxi/usual-position-golden.json")) {
			golden = JSON.readTree(in);
		}
		assertThat(golden.get("cases").size()).isGreaterThanOrEqualTo(10);
		for (JsonNode c : golden.get("cases")) {
			String name = c.get("name").asString();
			List<List<Slot>> lineups = new ArrayList<>();
			for (JsonNode lineup : c.get("lineups")) {
				List<Slot> slots = new ArrayList<>();
				for (JsonNode s : lineup) {
					slots.add(new Slot(intOrNull(s.get("player_id")), intOrNull(s.get("apifootball_id")),
							s.get("grid").isString() ? s.get("grid").asString() : null));
				}
				lineups.add(slots);
			}
			Optional<Usual> usual = UsualPosition.usual(lineups, c.get("playerId").asInt(),
					intOrNull(c.get("apifootballId")));
			JsonNode expected = c.get("expected");
			if (expected.get("x").isNull()) {
				assertThat(usual).as(name).isEmpty();
				continue;
			}
			assertThat(usual).as(name).isPresent();
			assertThat(usual.get().starts()).as(name + " starts").isEqualTo(expected.get("starts").asInt());
			assertThat(usual.get().x()).as(name + " x").isCloseTo(expected.get("x").asDouble(), within(1e-9));
			assertThat(usual.get().y()).as(name + " y").isCloseTo(expected.get("y").asDouble(), within(1e-9));
		}
	}

	@Test
	void leftIsZeroAndTheFrontRowIsOne() {
		// 4-4-2: 2:1 왼쪽 풀백, 4:2 오른쪽 공격수
		List<Slot> slots = new ArrayList<>(List.of(new Slot(1, null, "1:1"), new Slot(2, null, "2:1"),
				new Slot(3, null, "2:2"), new Slot(4, null, "2:3"), new Slot(5, null, "2:4"), new Slot(6, null, "3:1"),
				new Slot(7, null, "3:2"), new Slot(8, null, "3:3"), new Slot(9, null, "3:4"), new Slot(10, null, "4:1"),
				new Slot(11, null, "4:2")));
		assertThat(UsualPosition.spot(slots, 2, null)).contains(new Spot(0.125, 1.0 / 3));
		assertThat(UsualPosition.spot(slots, 11, null)).contains(new Spot(0.75, 1.0));
		assertThat(UsualPosition.spot(slots, 1, null)).contains(new Spot(0.5, 0.0));
	}

	@Test
	void fewerThanThreeStartsHasNoApiValue() {
		assertThat(new Usual(2, 0.5, 0.5).forApi()).isEmpty();
		assertThat(new Usual(3, 0.12345, 0.66666).forApi()).contains(new Spot(0.123, 0.667));
	}

	private static Integer intOrNull(JsonNode node) {
		return (node == null || node.isNull()) ? null : node.asInt();
	}

}
