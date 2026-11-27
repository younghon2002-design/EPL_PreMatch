package com.eplprematch.backend.game;

import java.time.DayOfWeek;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.TemporalAdjusters;

/**
 * 예측 게임의 날짜 기준은 KST (C1 frontend/src/api/local/game.js의 kstDay·mondayKey와 같다).
 * 출석은 KST 날짜마다 한 번, 주간 기본 지급은 KST 주(월요일 시작)마다 한 번.
 */
public final class KstCalendar {

	public static final ZoneId KST = ZoneId.of("Asia/Seoul");

	private KstCalendar() {
	}

	/** 그 순간의 KST 날짜 */
	public static LocalDate day(Instant at) {
		return at.atZone(KST).toLocalDate();
	}

	/** 그 순간이 속한 KST 주의 월요일 */
	public static LocalDate weekMonday(Instant at) {
		return day(at).with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY));
	}

}
