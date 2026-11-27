package com.eplprematch.backend.game;

import java.text.Normalizer;
import java.util.Locale;

/**
 * 닉네임 규칙 (C1 frontend/src/api/local/game.js와 같은 2~12자, 꺾쇠·따옴표·백틱 금지). 서버는 더해서:
 * <ul>
 * <li>앞뒤 공백을 빼고 NFC로 맞춘다. 길이는 프론트처럼 UTF-16 단위</li>
 * <li>제어·서식 문자(U+200B 너비 없는 공백, U+202E 방향 뒤집기 등)는 금지</li>
 * <li>중복은 대소문자를 무시한다(key = 소문자, Locale.ROOT)</li>
 * <li>예약: '모델 (기준선)'(랭킹의 모델 줄과 헷갈림), admin으로 시작, k6-로 시작(부하 테스트 전용, 헤더 X-Load-Test: k6가 있을 때만).
 * 예약은 '이미 쓰는 닉네임'(409 nickname: taken)으로 답한다(프론트 문구 그대로)</li>
 * </ul>
 */
final class Nicknames {

	static final int MIN = 2;

	static final int MAX = 12;

	static final String LOAD_TEST_PREFIX = "k6-";

	static final String MODEL_NAME = "모델 (기준선)";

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
			if ("<>\"'`".indexOf(c) >= 0) {
				return false;
			}
			int type = Character.getType(c);
			if (type == Character.CONTROL || type == Character.FORMAT || type == Character.LINE_SEPARATOR
					|| type == Character.PARAGRAPH_SEPARATOR || type == Character.PRIVATE_USE) {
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

	/** loadTest: 요청에 X-Load-Test: k6가 있음 */
	static boolean reserved(String nickname, boolean loadTest) {
		String key = key(nickname);
		return key.equals(key(MODEL_NAME)) || key.startsWith("admin") || (isLoadTest(nickname) && !loadTest);
	}

}
