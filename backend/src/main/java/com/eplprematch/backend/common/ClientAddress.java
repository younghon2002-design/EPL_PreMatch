package com.eplprematch.backend.common;

import java.util.Enumeration;

import jakarta.servlet.http.HttpServletRequest;

/**
 * 요청한 클라이언트의 IP (PerMinuteLimiter의 키). 기록하지 않는다.
 *
 * <p>
 * AWS에서는 ALB 뒤라 remoteAddr가 ALB 노드 주소다. ALB는 X-Forwarded-For 끝에 자기가 본 주소를 붙이므로 <b>마지막 값</b>을 쓴다
 * (앞쪽 값은 클라이언트가 지어 보낼 수 있다). 헤더가 여러 줄이면 모든 줄을 순서대로 이은 목록의 마지막 값, 곧 마지막 줄의 마지막
 * 값이다(getHeader는 첫 줄만 주므로 getHeaders로 읽는다, 11-27 리뷰 C1). 웹 서버 8080은 ALB 보안 그룹에서만 들어오므로
 * (infra/aws/asg.yaml) 그 마지막 값을 믿을 수 있다. 헤더가 없으면(로컬 개발) remoteAddr.
 */
public final class ClientAddress {

	private ClientAddress() {
	}

	public static String of(HttpServletRequest request) {
		String last = null;
		Enumeration<String> lines = request.getHeaders("X-Forwarded-For");
		while (lines != null && lines.hasMoreElements()) {
			String value = lastValue(lines.nextElement());
			if (value != null) {
				last = value;
			}
		}
		return (last != null) ? last : request.getRemoteAddr();
	}

	/** 쉼표로 나눈 값 가운데 비어 있지 않은 마지막 값, 없으면 null */
	private static String lastValue(String line) {
		if (line == null) {
			return null;
		}
		String[] parts = line.split(",");
		for (int i = parts.length - 1; i >= 0; i--) {
			String part = parts[i].trim();
			if (!part.isEmpty()) {
				return part;
			}
		}
		return null;
	}

}
