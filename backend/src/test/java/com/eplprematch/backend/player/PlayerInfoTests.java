package com.eplprematch.backend.player;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;

import org.junit.jupiter.api.Test;

/** 12-1 선수 정보: 보일 생년월일(계획 ③)과 나이. DB 없이 규칙만 본다 */
class PlayerInfoTests {

	private static LocalDate d(String text) {
		return (text == null) ? null : LocalDate.parse(text);
	}

	private static LocalDate pick(String fpl, String footballData, String wikidata) {
		return PlayerInfo.birthDate(d(fpl), d(footballData), d(wikidata));
	}

	@Test
	void fplWinsByDefaultEvenWhenFootballDataDiffers() {
		// 12-1 충돌 13건 모양: 하루 차이, 월·일 뒤바뀜, 연도 차이 → 위키데이터가 없으면 모두 FPL
		assertThat(pick("2003-10-30", "2003-10-31", null)).isEqualTo("2003-10-30");
		assertThat(pick("2004-02-06", "2004-06-02", null)).isEqualTo("2004-02-06");
		assertThat(pick("2002-10-21", "2000-01-12", null)).isEqualTo("2002-10-21");
		assertThat(pick("2001-09-05", "2001-09-05", "2001-09-05")).isEqualTo("2001-09-05");
		// 위키데이터가 FPL 편이면 그대로
		assertThat(pick("2003-08-13", "2003-07-11", "2003-08-13")).isEqualTo("2003-08-13");
	}

	@Test
	void wikidataSidingWithFootballDataOverridesFpl() {
		assertThat(pick("2003-08-13", "2003-07-11", "2003-07-11")).isEqualTo("2003-07-11");
	}

	@Test
	void januaryFirstFromFplGivesWayToAnotherDayInTheSameYear() {
		// football-data가 같은 해 다른 날 → football-data, 위키데이터가 있으면 위키데이터 먼저
		assertThat(pick("2002-01-01", "2002-06-10", null)).isEqualTo("2002-06-10");
		assertThat(pick("2002-01-01", "2002-06-10", "2002-06-11")).isEqualTo("2002-06-11");
		// 다른 해이거나 그쪽도 1월 1일이면 FPL 그대로 (Jensen·Onyeka처럼 둘 다 1월 1일)
		assertThat(pick("2002-01-01", "2003-06-10", null)).isEqualTo("2002-01-01");
		assertThat(pick("1996-01-01", "1996-01-01", null)).isEqualTo("1996-01-01");
		assertThat(pick("1996-01-01", null, "1996-01-01")).isEqualTo("1996-01-01");
	}

	@Test
	void withoutFplFootballDataThenWikidata() {
		assertThat(pick(null, "2005-12-17", "2005-12-18")).isEqualTo("2005-12-17");
		assertThat(pick(null, null, "2005-12-18")).isEqualTo("2005-12-18");
		assertThat(pick(null, "2005-01-01", "2005-12-18")).isEqualTo("2005-12-18");
		assertThat(pick(null, "2005-01-01", null)).isEqualTo("2005-01-01");
		assertThat(pick(null, null, null)).isNull();
	}

	@Test
	void ageIsFullYearsOnTheKstDay() {
		LocalDate born = LocalDate.parse("2004-11-29");
		assertThat(PlayerInfo.age(born, LocalDate.parse("2026-11-28"))).isEqualTo(21);
		assertThat(PlayerInfo.age(born, LocalDate.parse("2026-11-29"))).isEqualTo(22);
		assertThat(PlayerInfo.age(LocalDate.parse("2004-02-29"), LocalDate.parse("2026-02-28"))).isEqualTo(21);
		assertThat(PlayerInfo.age(LocalDate.parse("2004-02-29"), LocalDate.parse("2026-03-01"))).isEqualTo(22);
		assertThat(PlayerInfo.age(null, LocalDate.parse("2026-11-29"))).isNull();
		assertThat(PlayerInfo.age(LocalDate.parse("2027-01-01"), LocalDate.parse("2026-11-29"))).isNull();
	}

	@Test
	void todayIsTheKstDate() {
		// 11-28 15:30 UTC = 11-29 00:30 KST
		PlayerInfo info = new PlayerInfo(Clock.fixed(Instant.parse("2026-11-28T15:30:00Z"), ZoneOffset.UTC));
		assertThat(info.today()).isEqualTo("2026-11-29");
		assertThat(PlayerInfo.age(LocalDate.parse("2004-11-29"), info.today())).isEqualTo(22);
	}

}
