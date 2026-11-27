package com.eplprematch.backend.common;

import java.net.URI;
import java.util.Locale;

import jakarta.servlet.http.HttpServletRequest;

/**
 * 쓰기 요청이 이 사이트에서 왔는지 (뉴스 클릭, C2 예측 게임의 쓰기 요청). 다른 사이트가 숨겨서 부르는 것을 막는다.
 * <p>
 * Origin 헤더가 없으면(k6·curl, 같은 출처의 일부 요청) 통과한다. 있으면 그 host:port가 이 요청의 host:port와 같아야 한다
 * (기본 포트 80·443은 뺀다). "null"처럼 host·scheme이 없는 Origin은 다른 사이트로 본다.
 */
public final class SameOrigin {

	private SameOrigin() {
	}

	/** Origin이 없거나, 있으면 그 host:port가 이 요청의 host:port와 같다 (기본 포트 80·443은 뺀다) */
	public static boolean matches(HttpServletRequest request) {
		String origin = request.getHeader("Origin");
		if (origin == null) {
			return true;
		}
		URI uri;
		try {
			uri = URI.create(origin.trim());
		}
		catch (IllegalArgumentException ex) {
			return false;
		}
		if (uri.getHost() == null || uri.getScheme() == null) {
			return false;  // "null" 등
		}
		String scheme = uri.getScheme().toLowerCase(Locale.ROOT);
		return hostPort(uri.getHost(), uri.getPort(), scheme)
			.equals(hostPort(request.getServerName(), request.getServerPort(), request.getScheme()));
	}

	private static String hostPort(String host, int port, String scheme) {
		boolean standard = port == -1 || ("http".equals(scheme) && port == 80) || ("https".equals(scheme) && port == 443);
		return host.toLowerCase(Locale.ROOT) + (standard ? "" : ":" + port);
	}

}
