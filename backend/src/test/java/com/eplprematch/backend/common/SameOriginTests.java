package com.eplprematch.backend.common;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

/** SameOrigin: 뉴스 클릭과 C2 쓰기 요청이 함께 쓰는 Origin 규칙 */
class SameOriginTests {

	private static MockHttpServletRequest request(String scheme, String host, int port, String origin) {
		MockHttpServletRequest r = new MockHttpServletRequest("POST", "/api/x");
		r.setScheme(scheme);
		r.setServerName(host);
		r.setServerPort(port);
		if (origin != null) {
			r.addHeader("Origin", origin);
		}
		return r;
	}

	@Test
	void noOriginHeaderPasses() {
		assertThat(SameOrigin.matches(request("http", "localhost", 80, null))).isTrue();
	}

	@Test
	void sameHostAndPortPassesWithDefaultPortsLeftOut() {
		assertThat(SameOrigin.matches(request("http", "epl-alb-1.elb.amazonaws.com", 80, "http://epl-alb-1.elb.amazonaws.com")))
			.isTrue();
		assertThat(SameOrigin.matches(request("http", "localhost", 5173, "http://localhost:5173"))).isTrue();
		assertThat(SameOrigin.matches(request("http", "LocalHost", 80, "http://localhost:80"))).isTrue();
	}

	@Test
	void anotherHostPortOrAnOpaqueOriginIsRefused() {
		assertThat(SameOrigin.matches(request("http", "localhost", 80, "http://evil.example"))).isFalse();
		assertThat(SameOrigin.matches(request("http", "localhost", 80, "http://localhost:5173"))).isFalse();
		assertThat(SameOrigin.matches(request("http", "localhost", 80, "null"))).isFalse();
		assertThat(SameOrigin.matches(request("http", "localhost", 80, "http://local host"))).isFalse();
	}

}
