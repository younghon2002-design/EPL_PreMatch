package com.eplprematch.backend.match;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

/**
 * API-Football 경기 후 팀 통계 원본 해석 (팀 시즌 기록). 형식 A·B는 로컬 원본 100경기에서 본 두 모양이다.
 */
class MatchStatValuesTests {

	// 형식 A: Passes %·goals_prevented 있음, Free Kicks 없음
	private static final String FORMAT_A = """
			[{"type": "Shots on Goal", "value": 6}, {"type": "Shots off Goal", "value": 5}, {"type": "Total Shots", "value": 15},
			 {"type": "Fouls", "value": 10}, {"type": "Corner Kicks", "value": 6}, {"type": "Offsides", "value": null},
			 {"type": "Ball Possession", "value": "64%"}, {"type": "Yellow Cards", "value": 1}, {"type": "Red Cards", "value": null},
			 {"type": "Goalkeeper Saves", "value": 2}, {"type": "Total passes", "value": 500},
			 {"type": "Passes accurate", "value": 450}, {"type": "Passes %", "value": "99%"},
			 {"type": "expected_goals", "value": "1.88"}, {"type": "goals_prevented", "value": "-0.56"}]
			""";

	// 형식 B: Free Kicks 있음, Passes %·goals_prevented 없음. 카드 둘 다 null
	private static final String FORMAT_B = """
			[{"type": "Shots on Goal", "value": 2}, {"type": "Total Shots", "value": 8}, {"type": "Fouls", "value": 14},
			 {"type": "Corner Kicks", "value": 3}, {"type": "Ball Possession", "value": "36%"},
			 {"type": "Yellow Cards", "value": null}, {"type": "Red Cards", "value": null},
			 {"type": "Total passes", "value": 300}, {"type": "Passes accurate", "value": 230},
			 {"type": "expected_goals", "value": "0.35"}, {"type": "Free Kicks", "value": 7}]
			""";

	@Test
	void readsFormatA() {
		MatchStatValues v = MatchStatValues.parse(FORMAT_A);
		assertThat(v.shots()).isEqualByComparingTo("15");
		assertThat(v.shotsOnTarget()).isEqualByComparingTo("6");
		assertThat(v.possession()).isEqualByComparingTo("64");
		assertThat(v.totalPasses()).isEqualByComparingTo("500");
		assertThat(v.accuratePasses()).isEqualByComparingTo("450");
		assertThat(v.corners()).isEqualByComparingTo("6");
		assertThat(v.fouls()).isEqualByComparingTo("10");
		assertThat(v.yellowCards()).isEqualByComparingTo("1");
		assertThat(v.redCards()).isEqualByComparingTo("0");
		assertThat(v.xg()).isEqualByComparingTo("1.88");
	}

	@Test
	void readsFormatBWithNullCardsAsZero() {
		MatchStatValues v = MatchStatValues.parse(FORMAT_B);
		assertThat(v.shots()).isEqualByComparingTo("8");
		assertThat(v.possession()).isEqualByComparingTo("36");
		assertThat(v.totalPasses()).isEqualByComparingTo("300");
		assertThat(v.accuratePasses()).isEqualByComparingTo("230");
		assertThat(v.yellowCards()).isEqualByComparingTo("0");
		assertThat(v.redCards()).isEqualByComparingTo("0");
		assertThat(v.xg()).isEqualByComparingTo("0.35");
	}

	@Test
	void aMissingCardItemIsUnknownNotZero() {
		MatchStatValues v = MatchStatValues.parse("""
				[{"type": "Total Shots", "value": 9}]
				""");
		assertThat(v.yellowCards()).isNull();
		assertThat(v.redCards()).isNull();
		assertThat(v.fouls()).isNull();
	}

	@Test
	void otherNullsAndUnreadableValuesAreUnknown() {
		MatchStatValues v = MatchStatValues.parse("""
				[{"type": "Fouls", "value": null}, {"type": "Total Shots"}, {"type": "Ball Possession", "value": "N/A"},
				 {"type": "expected_goals", "value": ""}, {"type": "Corner Kicks", "value": true},
				 {"type": "Yellow Cards", "value": "x"}]
				""");
		assertThat(v.fouls()).isNull();
		assertThat(v.shots()).isNull();
		assertThat(v.possession()).isNull();
		assertThat(v.xg()).isNull();
		assertThat(v.corners()).isNull();
		// 값이 null이 아니고 숫자도 아니면 카드도 0이 아니라 모름
		assertThat(v.yellowCards()).isNull();
	}

	@Test
	void numbersAndNumericStringsAreBothRead() {
		MatchStatValues v = MatchStatValues.parse("""
				[{"type": "Ball Possession", "value": 52}, {"type": "expected_goals", "value": 2.1},
				 {"type": "Total Shots", "value": " 12 "}, {"type": "Red Cards", "value": "1"},
				 {"type": "Passes accurate", "value": "75 %"}]
				""");
		assertThat(v.possession()).isEqualByComparingTo("52");
		assertThat(v.xg()).isEqualByComparingTo("2.1");
		assertThat(v.shots()).isEqualByComparingTo("12");
		assertThat(v.redCards()).isEqualByComparingTo("1");
		assertThat(v.accuratePasses()).isEqualByComparingTo("75");
	}

	@Test
	void theLastValueWinsForARepeatedType() {
		MatchStatValues v = MatchStatValues.parse("""
				[{"type": "Total Shots", "value": 3}, {"type": "Total Shots", "value": 11}]
				""");
		assertThat(v.shots()).isEqualByComparingTo("11");
	}

	@Test
	void noRowOrNotAnArray() {
		assertThat(MatchStatValues.parse(null)).isNull();
		MatchStatValues v = MatchStatValues.parse("{}");
		assertThat(v.shots()).isNull();
		assertThat(v.yellowCards()).isNull();
	}

}
