package com.eplprematch.backend.player;

import java.time.Clock;
import java.time.LocalDate;
import java.time.Period;
import java.time.ZoneId;

import org.springframework.stereotype.Component;

/**
 * 선수 정보 필드(12-1, docs/intent/stage-player-info.md): 보일 생년월일과 나이.
 *
 * <p>
 * 생년월일은 출처마다 따로 저장돼 있다(V14: FPL·football-data·위키데이터). 보일 값은 여기 한 곳에서 고른다(계획 ③):
 * <ol>
 * <li>기본은 FPL 값</li>
 * <li>FPL 값이 1월 1일(임시값일 수 있음)이고 위키데이터·football-data가 같은 해의 다른 날짜면 그 값(위키데이터 먼저)</li>
 * <li>FPL과 football-data가 다르고 위키데이터가 football-data와 같으면 football-data 값(2 대 1)</li>
 * <li>FPL 값이 없으면 football-data, 그다음 위키데이터(football-data가 1월 1일이고 위키데이터가 같은 해 다른 날이면 위키데이터)</li>
 * </ol>
 * 위키데이터 값은 일 정밀도이고 값이 하나일 때만 저장된다. 나이는 KST 오늘 기준 만 나이다.
 */
@Component
public class PlayerInfo {

	static final ZoneId KST = ZoneId.of("Asia/Seoul");

	private final Clock clock;

	public PlayerInfo(Clock clock) {
		this.clock = clock;
	}

	public LocalDate today() {
		return LocalDate.now(clock.withZone(KST));
	}

	public static LocalDate birthDate(Player p) {
		return birthDate(p.getFplBirthDate(), p.getFdBirthDate(), p.getWikidataBirthDate());
	}

	/** 계획 ③의 규칙. 셋 다 없으면 null */
	public static LocalDate birthDate(LocalDate fpl, LocalDate footballData, LocalDate wikidata) {
		if (fpl == null) {
			if (footballData == null) {
				return wikidata;
			}
			return (isJanuaryFirst(footballData) && otherDayInYear(wikidata, footballData)) ? wikidata : footballData;
		}
		if (isJanuaryFirst(fpl)) {
			if (otherDayInYear(wikidata, fpl)) {
				return wikidata;
			}
			if (otherDayInYear(footballData, fpl)) {
				return footballData;
			}
			return fpl;
		}
		if (footballData != null && !footballData.equals(fpl) && footballData.equals(wikidata)) {
			return footballData;
		}
		return fpl;
	}

	/** 만 나이. 생년월일이 없거나 오늘보다 뒤면 null */
	public static Integer age(LocalDate birth, LocalDate today) {
		if (birth == null || birth.isAfter(today)) {
			return null;
		}
		return Period.between(birth, today).getYears();
	}

	public Integer age(Player p) {
		return age(birthDate(p), today());
	}

	static boolean isJanuaryFirst(LocalDate day) {
		return day != null && day.getMonthValue() == 1 && day.getDayOfMonth() == 1;
	}

	private static boolean otherDayInYear(LocalDate other, LocalDate januaryFirst) {
		return other != null && !isJanuaryFirst(other) && other.getYear() == januaryFirst.getYear();
	}

}
