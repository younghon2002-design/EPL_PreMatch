package com.eplprematch.backend.game;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.Locale;
import java.util.Optional;
import java.util.regex.Pattern;

/**
 * 쿠키 토큰과 복구 코드. 원문은 응답(쿠키·복구 코드 한 번)으로만 나가고, DB에는 SHA-256만 저장한다. 로그에 남기지 않는다.
 * <ul>
 * <li>토큰: 32바이트 난수 base64url(패딩 없음, 43자)</li>
 * <li>복구 코드: Crockford Base32 16자(80비트) {@code XXXX-XXXX-XXXX-XXXX}. 입력은 대문자로 바꾸고 하이픈·공백을 빼고 O→0, I·L→1로
 * 읽는다. 80비트라 해시에 소금이 없어도 추측이 사실상 불가능하다</li>
 * </ul>
 */
final class GameSecrets {

	static final String ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

	static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{43}");

	private static final SecureRandom RANDOM = new SecureRandom();

	private GameSecrets() {
	}

	static String newToken() {
		byte[] bytes = new byte[32];
		RANDOM.nextBytes(bytes);
		return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
	}

	/** 16자를 4자씩 하이픈으로 */
	static String newRecoveryCode() {
		StringBuilder sb = new StringBuilder(19);
		for (int i = 0; i < 16; i++) {
			if (i > 0 && i % 4 == 0) {
				sb.append('-');
			}
			sb.append(ALPHABET.charAt(RANDOM.nextInt(ALPHABET.length())));
		}
		return sb.toString();
	}

	/** 사람이 친 복구 코드 → 하이픈 없는 16자, 형식이 아니면 empty */
	static Optional<String> normalizeRecoveryCode(String input) {
		if (input == null) {
			return Optional.empty();
		}
		StringBuilder sb = new StringBuilder(16);
		for (char c : input.toUpperCase(Locale.ROOT).toCharArray()) {
			if (c == '-' || Character.isWhitespace(c)) {
				continue;
			}
			char d = switch (c) {
				case 'O' -> '0';
				case 'I', 'L' -> '1';
				default -> c;
			};
			if (ALPHABET.indexOf(d) < 0 || sb.length() == 16) {
				return Optional.empty();
			}
			sb.append(d);
		}
		return (sb.length() == 16) ? Optional.of(sb.toString()) : Optional.empty();
	}

	static byte[] sha256(String value) {
		try {
			return MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
		}
		catch (NoSuchAlgorithmException ex) {
			throw new IllegalStateException(ex);
		}
	}

	/** 복구 코드의 저장용 해시 (정규화한 16자 기준) */
	static byte[] recoveryHash(String normalized) {
		return sha256("recovery:" + normalized);
	}

	static byte[] tokenHash(String token) {
		return sha256("token:" + token);
	}

}
