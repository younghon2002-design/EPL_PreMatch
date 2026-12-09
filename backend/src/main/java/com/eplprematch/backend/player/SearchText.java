package com.eplprematch.backend.player;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * 선수 검색의 글자 맞추기 (12-09). 대소문자·띄어쓰기·악센트 차이를 무시하려고 검색어와 이름을 같은 모양으로 바꾼다.
 * DB 확장(unaccent) 없이 Java에서 한다. 프론트 frontend/src/lib/search.js의 normalizeSearch와 같은 단계다.
 * <ol>
 * <li>소문자 (Locale.ROOT)</li>
 * <li>NFKD로 나눈 뒤 결합 문자(\p{M})를 지운다: é→e, ö→o, ć→c. 전각 글자도 반각이 된다</li>
 * <li>NFKD로 나뉘지 않는 글자를 바꾼다: ø→o, đ→d, ı→i, ł→l, ß→ss, æ→ae, œ→oe, þ→th, ð→d
 * (운영 FPL 선수 이름에 Ø·Đ·ı·ß가 있다)</li>
 * <li>공백·점·하이픈·작은따옴표·가운뎃점을 지운다: '반 다이크' = '반다이크', 'B.Fernandes' = 'bfernandes'</li>
 * <li>NFC로 다시 묶는다. 한글 음절은 2단계에서 자모로 나뉘었다가 여기서 원래대로 돌아온다</li>
 * </ol>
 */
public final class SearchText {

	private static final Pattern MARKS = Pattern.compile("\\p{M}+");

	private static final Pattern SEPARATORS = Pattern.compile("[\\s\\p{Z}.\\-'’·]+");

	private SearchText() {
	}

	public static String normalize(String text) {
		if (text == null) {
			return "";
		}
		String s = text.toLowerCase(Locale.ROOT);
		s = MARKS.matcher(Normalizer.normalize(s, Normalizer.Form.NFKD)).replaceAll("");
		s = replaceUndecomposed(s);
		s = SEPARATORS.matcher(s).replaceAll("");
		return Normalizer.normalize(s, Normalizer.Form.NFC);
	}

	/**
	 * 이름 하나의 검색 키: 단어가 시작하는 자리마다 끝까지 이어 붙인 값. '버질 반 다이크' → 버질반다이크, 반다이크, 다이크.
	 * 그래서 '반다이크'·'사카'(부카요 사카)는 '정확히 일치'가 된다. 빈 이름은 키가 없다.
	 */
	public static List<String> keys(String name) {
		List<String> keys = new ArrayList<>();
		if (name == null) {
			return keys;
		}
		List<String> words = new ArrayList<>();
		for (String word : SEPARATORS.split(name)) {
			String normalized = normalize(word);
			if (!normalized.isEmpty()) {
				words.add(normalized);
			}
		}
		for (int i = 0; i < words.size(); i++) {
			keys.add(String.join("", words.subList(i, words.size())));
		}
		return keys;
	}

	private static String replaceUndecomposed(String s) {
		StringBuilder out = new StringBuilder(s.length());
		for (int i = 0; i < s.length(); i++) {
			char c = s.charAt(i);
			switch (c) {
				case 'ø' -> out.append('o');
				case 'đ', 'ð' -> out.append('d');
				case 'ı' -> out.append('i');
				case 'ł' -> out.append('l');
				case 'ß' -> out.append("ss");
				case 'æ' -> out.append("ae");
				case 'œ' -> out.append("oe");
				case 'þ' -> out.append("th");
				default -> out.append(c);
			}
		}
		return out.toString();
	}

}
