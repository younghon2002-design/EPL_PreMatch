package com.eplprematch.backend.game;

import java.time.Duration;

import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseCookie;

/**
 * 세션 쿠키 epl_game: HttpOnly(스크립트가 못 읽음), SameSite=Lax(다른 사이트의 POST·PUT에 안 붙음), Path=/api.
 * HTTPS가 없어 Secure는 붙이지 않는다(평문으로 오간다. 가상 포인트 게임이라 감수, conventions). 같은 출처라 프론트는 따로 할 일이 없다.
 */
final class GameCookie {

	static final String NAME = "epl_game";

	private GameCookie() {
	}

	/** 형식이 맞는 토큰만, 없으면 null */
	static String read(HttpServletRequest request) {
		Cookie[] cookies = request.getCookies();
		if (cookies == null) {
			return null;
		}
		for (Cookie c : cookies) {
			if (NAME.equals(c.getName()) && c.getValue() != null && GameSecrets.TOKEN.matcher(c.getValue()).matches()) {
				return c.getValue();
			}
		}
		return null;
	}

	static void set(HttpServletResponse response, String token, Duration maxAge) {
		response.addHeader(HttpHeaders.SET_COOKIE, base(token).maxAge(maxAge).build().toString());
	}

	static void clear(HttpServletResponse response) {
		response.addHeader(HttpHeaders.SET_COOKIE, base("").maxAge(0).build().toString());
	}

	private static ResponseCookie.ResponseCookieBuilder base(String value) {
		return ResponseCookie.from(NAME, value).httpOnly(true).sameSite("Lax").path("/api");
	}

}
