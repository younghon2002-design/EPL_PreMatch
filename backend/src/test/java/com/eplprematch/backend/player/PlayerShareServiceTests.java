package com.eplprematch.backend.player;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import com.eplprematch.backend.player.PlayerMatchStatRepository.ShareMatchRow;
import com.eplprematch.backend.player.PlayerShareService.TeamShares;
import com.eplprematch.backend.team.KeyPlayerCalculator;
import com.eplprematch.backend.team.TeamDetail.KeyPlayer;

/**
 * PlayerShareService.compute·rank의 경계 (DB 없음). 정의는 PlayerShareService 맨 위(11-26 팀원):
 * w = 0.5^(age/10), attShare = Σw(xg+xa) 비중, dfnShare = Σw·pw·minutes 비중, 소수 4자리, 분모 0이면 null.
 */
class PlayerShareServiceTests {

	private static ShareMatchRow row(int player, String position, int match, String xg, String xa, Integer minutes) {
		return new ShareMatchRow(player, position, match, (xg != null) ? new BigDecimal(xg) : null,
				(xa != null) ? new BigDecimal(xa) : null, (minutes != null) ? minutes.shortValue() : null);
	}

	private static Player player(int id, String webName, String position, String status) {
		Player p = new Player();
		ReflectionTestUtils.setField(p, "playerId", id);
		ReflectionTestUtils.setField(p, "webName", webName);
		ReflectionTestUtils.setField(p, "position", position);
		ReflectionTestUtils.setField(p, "status", status);
		return p;
	}

	private static List<Integer> matches(int count) {
		List<Integer> ids = new ArrayList<>();
		for (int i = 0; i < count; i++) {
			ids.add(100 + i);
		}
		return ids;
	}

	@Test
	void weightsHalveEveryTenFinishedMatches() {
		// age 0과 age 10: 가중치 1과 0.5 → 1 : 0.5
		TeamShares s = PlayerShareService.compute(matches(11),
				List.of(row(1, "FWD", 100, "1.00", null, 90), row(2, "FWD", 110, "1.00", null, 90)));
		assertThat(s.of(1).attShare()).isEqualTo(0.6667);
		assertThat(s.of(2).attShare()).isEqualTo(0.3333);
		assertThat(s.of(1).weightedMinutes()).isEqualTo(90.0);
		assertThat(s.of(2).weightedMinutes()).isCloseTo(45.0, within(1e-12));
	}

	@Test
	void ageCountsFinishedMatchesWithoutRecordsAndIgnoresOtherMatches() {
		// 101은 끝났지만 기록이 없어도 age 1 자리를 차지한다 → 102는 age 2 (w = 0.5^0.2 = 0.8706)
		// 999는 끝난 경기 목록에 없어(예정·연기) 쓰지 않는다
		TeamShares s = PlayerShareService.compute(List.of(100, 101, 102),
				List.of(row(1, "FWD", 100, "1.00", null, 90), row(2, "FWD", 102, "1.00", null, 90),
						row(3, "FWD", 999, "5.00", null, 90)));
		double w2 = Math.pow(0.5, 0.2);
		assertThat(s.of(1).attShare()).isEqualTo(PlayerShareService.round(1 / (1 + w2)));
		assertThat(s.of(1).attShare()).isEqualTo(0.5346);
		assertThat(s.of(2).attShare()).isEqualTo(0.4654);
		assertThat(s.byPlayer()).doesNotContainKey(3);
	}

	@Test
	void nullXgOrXaCountsAsZero() {
		TeamShares s = PlayerShareService.compute(List.of(100),
				List.of(row(1, "MID", 100, null, "0.20", 90), row(2, "MID", 100, "0.20", null, 90)));
		assertThat(s.of(1).attShare()).isEqualTo(0.5);
		assertThat(s.of(2).attShare()).isEqualTo(0.5);
		assertThat(s.of(1).xg()).isEqualByComparingTo("0");
	}

	@Test
	void zeroDenominatorsGiveNull() {
		// 기록 없음: 둘 다 null, 기록이 없는 선수도 null
		TeamShares none = PlayerShareService.compute(List.of(100), List.of());
		assertThat(none.empty()).isTrue();
		assertThat(none.of(7).attShare()).isNull();
		assertThat(none.of(7).dfnShare()).isNull();
		assertThat(none.of(7).xg()).isNull();
		// xg·xa가 모두 NULL: attShare만 null
		TeamShares noXg = PlayerShareService.compute(List.of(100),
				List.of(row(1, "DEF", 100, null, null, 90), row(2, "GKP", 100, null, null, 90)));
		assertThat(noXg.of(1).attShare()).isNull();
		assertThat(noXg.of(1).dfnShare()).isEqualTo(0.5);
		// FWD뿐: pw가 0이라 수비 분모가 0 → dfnShare null, attShare는 값. 분모가 있는데 기록이 없는 선수는 0
		TeamShares forwards = PlayerShareService.compute(List.of(100),
				List.of(row(1, "FWD", 100, "0.30", "0.10", 90), row(2, "FWD", 100, "0.10", null, 90)));
		assertThat(forwards.of(1).dfnShare()).isNull();
		assertThat(forwards.of(1).attShare()).isEqualTo(0.8);
		assertThat(forwards.of(9).attShare()).isEqualTo(0.0);
		assertThat(forwards.of(9).dfnShare()).isNull();
		assertThat(forwards.empty()).isFalse();
	}

	@Test
	void defenceWeightsByPosition() {
		// 한 경기 90분씩: 분모 = 90 + 90 + 0.5 × 90 + 0 × 90 = 225
		TeamShares s = PlayerShareService.compute(List.of(100),
				List.of(row(1, "GKP", 100, null, null, 90), row(2, "DEF", 100, null, null, 90),
						row(3, "MID", 100, null, null, 90), row(4, "FWD", 100, null, null, 90)));
		assertThat(s.of(1).dfnShare()).isEqualTo(0.4);
		assertThat(s.of(2).dfnShare()).isEqualTo(0.4);
		assertThat(s.of(3).dfnShare()).isEqualTo(0.2);
		assertThat(s.of(4).dfnShare()).isEqualTo(0.0);
	}

	@Test
	void sharesAddUpToOneBeforeRoundingAndAreRoundedHalfUpToFourPlaces() {
		TeamShares s = PlayerShareService.compute(List.of(100, 101),
				List.of(row(1, "MID", 100, "0.10", "0.20", 90), row(2, "DEF", 100, "0.30", null, 45),
						row(3, "GKP", 101, "0.05", "0.05", 90), row(1, "MID", 101, "0.40", null, 20)));
		double att = s.byPlayer().values().stream().mapToDouble((x) -> x.attShare()).sum();
		double dfn = s.byPlayer().values().stream().mapToDouble((x) -> x.dfnShare()).sum();
		assertThat(att).isCloseTo(1.0, within(0.0003));
		assertThat(dfn).isCloseTo(1.0, within(0.0003));
		for (var share : s.byPlayer().values()) {
			assertThat(BigDecimal.valueOf(share.attShare()).scale()).isLessThanOrEqualTo(4);
			assertThat(BigDecimal.valueOf(share.dfnShare()).scale()).isLessThanOrEqualTo(4);
		}
		assertThat(PlayerShareService.round(0.12345)).isEqualTo(0.1235);
		assertThat(PlayerShareService.round(0.12344)).isEqualTo(0.1234);
		assertThat(PlayerShareService.round(null)).isNull();
	}

	@Test
	void rankGoesByScoreThenWeightedMinutesThenNameThenId() {
		// 공격 기록만 다르다(FWD·수비 분모는 DEF 한 명이 만든다)
		TeamShares s = PlayerShareService.compute(List.of(100),
				List.of(row(1, "FWD", 100, "0.10", null, 90),    // Zed: 같은 비중, 더 많이 뛰었다 (이름은 뒤)
						row(2, "FWD", 100, "0.10", null, 30),    // Amy
						row(3, "FWD", 100, "0.05", null, 60),    // Cole: 아래 Abe와 모두 같다 → 이름순
						row(4, "FWD", 100, "0.05", null, 60),    // Abe
						row(5, "FWD", 100, "0.02", null, 10),    // Same(id 5)
						row(6, "FWD", 100, "0.02", null, 10),    // Same(id 6) → id 순
						row(7, "DEF", 100, null, null, 90)));
		List<Player> roster = List.of(player(6, "Same", "FWD", "a"), player(2, "Amy", "FWD", "a"),
				player(7, "Keeper", "DEF", "a"), player(3, "Cole", "FWD", "d"), player(5, "Same", "FWD", "a"),
				player(1, "Zed", "FWD", "i"), player(4, "Abe", "FWD", "s"), player(8, "Gone", "FWD", "u"),
				player(9, "Unregistered", "GKP", "n"));
		List<Integer> order = PlayerShareService.rank(roster, s).stream().map(Player::getPlayerId).toList();
		// DEF(7)는 dfnShare 1 → 맨 앞. Zed(1)는 이름이 뒤지만 가중 출전 시간이 많아 Amy(2)보다 앞. u·n은 빠지고 i·s·d는 남는다
		assertThat(order).containsExactly(7, 1, 2, 4, 3, 5, 6);
	}

	@Test
	void keyPlayersAreTheFirstSixOrFewer() {
		TeamShares s = PlayerShareService.compute(List.of(100),
				List.of(row(1, "GKP", 100, null, null, 90), row(2, "DEF", 100, "0.10", null, 90),
						row(3, "MID", 100, "0.30", "0.10", 90), row(4, "FWD", 100, "0.50", null, 90),
						row(5, "FWD", 100, "0.20", null, 90), row(6, "MID", 100, "0.10", null, 90),
						row(7, "DEF", 100, null, null, 45), row(8, "FWD", 100, null, null, 10)));
		List<Player> roster = List.of(player(1, "Keeper", "GKP", "a"), player(2, "Back", "DEF", "a"),
				player(3, "Mid", "MID", "a"), player(4, "Nine", "FWD", "a"), player(5, "Ten", "FWD", "a"),
				player(6, "Eight", "MID", "a"), player(7, "Sub", "DEF", "a"), player(8, "Kid", "FWD", "a"));
		List<KeyPlayer> six = new KeyPlayerCalculator().select(roster, s);
		assertThat(six).hasSize(6);
		assertThat(six.stream().map(KeyPlayer::id).toList())
			.isEqualTo(PlayerShareService.rank(roster, s).stream().limit(6).map(Player::getPlayerId).toList());
		assertThat(six.stream().map(KeyPlayer::position)).contains("GKP");
		assertThat(new KeyPlayerCalculator().select(roster.subList(0, 3), s)).hasSize(3);
	}

}
