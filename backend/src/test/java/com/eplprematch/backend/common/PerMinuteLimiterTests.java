package com.eplprematch.backend.common;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;

import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

/** PerMinuteLimiter (1분 고정 창, 키마다)와 ClientAddress (X-Forwarded-For 마지막 값) */
class PerMinuteLimiterTests {

	/** 테스트가 시각을 옮기는 시계 */
	private static final class MovableClock extends Clock {

		Instant now = Instant.parse("2026-12-01T00:00:10Z");

		void add(Duration d) {
			now = now.plus(d);
		}

		@Override
		public ZoneId getZone() {
			return ZoneId.of("UTC");
		}

		@Override
		public Clock withZone(ZoneId zone) {
			return this;
		}

		@Override
		public Instant instant() {
			return now;
		}

	}

	@Test
	void allowsLimitPerKeyPerMinuteThenRefusesUntilTheNextMinute() {
		MovableClock clock = new MovableClock();
		PerMinuteLimiter limiter = new PerMinuteLimiter(3, clock);
		assertThat(limiter.tryAcquire("a")).isTrue();
		assertThat(limiter.tryAcquire("a")).isTrue();
		assertThat(limiter.tryAcquire("a")).isTrue();
		assertThat(limiter.tryAcquire("a")).isFalse();
		assertThat(limiter.tryAcquire("b")).isTrue();      // 키마다 따로
		clock.add(Duration.ofSeconds(49));                 // 00:00:59 같은 창
		assertThat(limiter.tryAcquire("a")).isFalse();
		clock.add(Duration.ofSeconds(1));                  // 00:01:00 새 창
		assertThat(limiter.tryAcquire("a")).isTrue();
	}

	@Test
	void manyKeysAreCleanedSoMemoryStaysBounded() {
		MovableClock clock = new MovableClock();
		PerMinuteLimiter limiter = new PerMinuteLimiter(1, clock);
		for (int i = 0; i <= PerMinuteLimiter.MAX_KEYS; i++) {
			limiter.tryAcquire("old-" + i);
		}
		clock.add(Duration.ofMinutes(1));
		limiter.tryAcquire("new");
		assertThat(limiter.keys()).isEqualTo(1);   // 지난 창은 지운다
		for (int i = 0; i <= PerMinuteLimiter.MAX_KEYS + 1; i++) {
			limiter.tryAcquire("now-" + i);
		}
		assertThat(limiter.keys()).isLessThanOrEqualTo(PerMinuteLimiter.MAX_KEYS + 1);
	}

	@Test
	void limitMustBePositive() {
		assertThatThrownBy(() -> new PerMinuteLimiter(0, Clock.systemUTC())).isInstanceOf(IllegalArgumentException.class);
	}

	@Test
	void clientAddressIsTheLastForwardedValueOrTheRemoteAddress() {
		MockHttpServletRequest request = new MockHttpServletRequest();
		request.setRemoteAddr("172.31.5.6");                                   // ALB 노드
		assertThat(ClientAddress.of(request)).isEqualTo("172.31.5.6");
		request.addHeader("X-Forwarded-For", "6.6.6.6, 203.0.113.9");           // 앞은 클라이언트가 지어낼 수 있다
		assertThat(ClientAddress.of(request)).isEqualTo("203.0.113.9");
		MockHttpServletRequest blank = new MockHttpServletRequest();
		blank.setRemoteAddr("10.0.0.1");
		blank.addHeader("X-Forwarded-For", "203.0.113.9, ");
		assertThat(ClientAddress.of(blank)).isEqualTo("203.0.113.9");
		MockHttpServletRequest empty = new MockHttpServletRequest();
		empty.setRemoteAddr("10.0.0.1");
		empty.addHeader("X-Forwarded-For", " , ");
		assertThat(ClientAddress.of(empty)).isEqualTo("10.0.0.1");
	}

}
