package com.eplprematch.backend.common;

import jakarta.servlet.http.HttpServletRequest;

/**
 * 요청한 클라이언트의 IP (PerMinuteLimiter의 키). 기록하지 않는다.
 *
 * <p>
 * AWS에서는 ALB 뒤라 remoteAddr가 ALB 노드 주소다. ALB는 X-Forwarded-For 끝에 자기가 본 주소를 붙이므로 <b>마지막 값</b>을 쓴다
 * (앞쪽 값은 클라이언트가 지어 보낼 수 있다). 웹 서버 8080은 ALB 보안 그룹에서만 들어오므로(infra/aws/asg.yaml) 그 마지막 값을
 * 믿을 수 있다. 헤더가 없으면(로컬 개발) remoteAddr.
 */
public final class ClientAddress {

	private ClientAddress() {
	}

	public static String of(HttpServletRequest request) {
		String forwarded = request.getHeader("X-Forwarded-For");
		if (forwarded != null) {
			String[] parts = forwarded.split(",");
			for (int i = parts.length - 1; i >= 0; i--) {
				String part = parts[i].trim();
				if (!part.isEmpty()) {
					return part;
				}
			}
		}
		return request.getRemoteAddr();
	}

}
