package com.eplprematch.backend.game;

import java.text.Normalizer;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * 닉네임 규칙 (C1 frontend/src/api/local/game.js와 같은 2~12자, 꺾쇠·따옴표·백틱 금지). 서버는 더해서:
 * <ul>
 * <li>앞뒤 공백을 빼고 NFC로 맞춘다. 길이는 프론트처럼 UTF-16 단위</li>
 * <li>제어·서식 문자(U+200B 너비 없는 공백, U+202E 방향 뒤집기 등)는 금지</li>
 * <li>빈칸처럼 보이는 문자 금지(리뷰 ⑪): 한글 채움 문자(U+115F·U+1160·U+3164·U+FFA0)와 U+0020이 아닌 공백 문자(NBSP U+00A0,
 * U+3000 전각 공백 등. strip()이 NBSP를 공백으로 보지 않아 빈 닉네임처럼 보이는 이름이 됐다)</li>
 * <li>중복은 대소문자를 무시한다(key = 소문자, Locale.ROOT)</li>
 * <li>예약: '모델 (기준선)'(랭킹의 모델 줄과 헷갈림), admin으로 시작, k6-로 시작(부하 테스트 전용, 헤더 X-Load-Test: k6가 있을 때만).
 * 예약은 NFKC로 바꾸고 소문자로 한 뒤 공백·괄호를 뺀 키로 비교한다(리뷰 ⑪: '모델(기준선)', 'ＡＤＭＩＮ', 'ad min' 같은 비슷한 이름).
 * 예약은 '이미 쓰는 닉네임'(409 nickname: taken)으로 답한다(프론트 문구 그대로)</li>
 * </ul>
 */
final class Nicknames {

	static final int MIN = 2;

	static final int MAX = 12;

	static final String LOAD_TEST_PREFIX = "k6-";

	static final String MODEL_NAME = "모델 (기준선)";

	/** 한글 채움 문자: 범주는 글자(Lo)지만 화면에 아무것도 보이지 않는다 */
	private static final String HANGUL_FILLERS = "ᅟᅠㅤﾠ";

	/** 예약어 비교에서 빼는 문자: 공백(NFKC 뒤라 전각·NBSP도 U+0020)과 괄호 */
	private static final Pattern RESERVED_IGNORED = Pattern.compile("[\\s()]");

	private Nicknames() {
	}

	static String clean(String raw) {
		return (raw == null) ? "" : Normalizer.normalize(raw.strip(), Normalizer.Form.NFC);
	}

	static boolean valid(String nickname) {
		if (nickname.length() < MIN || nickname.length() > MAX) {
			return false;
		}
		for (int i = 0; i < nickname.length(); i++) {
			char c = nickname.charAt(i);
			if ("<>\"'`".indexOf(c) >= 0 || HANGUL_FILLERS.indexOf(c) >= 0) {
				return false;
			}
			int type = Character.getType(c);
			if (type == Character.CONTROL || type == Character.FORMAT || type == Character.LINE_SEPARATOR
					|| type == Character.PARAGRAPH_SEPARATOR || type == Character.PRIVATE_USE
					|| (type == Character.SPACE_SEPARATOR && c != ' ')) {
				return false;
			}
		}
		return true;
	}

	static String key(String nickname) {
		return nickname.toLowerCase(Locale.ROOT);
	}

	static boolean isLoadTest(String nickname) {
		return key(nickname).startsWith(LOAD_TEST_PREFIX);
	}

	/** 예약어 비교용 키: NFKC → 소문자 → 공백·괄호 빼기 */
	static String reservedKey(String nickname) {
		String folded = Normalizer.normalize(nickname, Normalizer.Form.NFKC).toLowerCase(Locale.ROOT);
		return RESERVED_IGNORED.matcher(folded).replaceAll("");
	}

	/** loadTest: 요청에 X-Load-Test: k6가 있음 */
	static boolean reserved(String nickname, boolean loadTest) {
		String key = reservedKey(nickname);
		return key.equals(reservedKey(MODEL_NAME)) || key.startsWith("admin") || (key.startsWith(LOAD_TEST_PREFIX) && !loadTest);
	}

}
