package com.eplprematch.backend.common;

import java.time.Clock;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 키(클라이언트 IP 등)마다 1분 고정 창에서 limit번까지 허용하는 메모리 제한 (뉴스 클릭, 나중에 C2 예측 제출과 합칠 수 있게 작게 둔다).
 * <ul>
 * <li>서버마다 따로 센다: ASG가 N대면 ALB가 요청을 나누므로 실제 상한은 N배까지 느슨해진다(감수, conventions)</li>
 * <li>재시작하면 비운다. 누가 눌렀는지는 이 메모리에만 1분 동안 있고 DB·로그에 남기지 않는다</li>
 * <li>키가 상한(기본 MAX_KEYS)을 넘으면 지난 창을 지우고, 그래도 넘으면 모두 비운다(그 순간은 허용 쪽으로 실패한다)</li>
 * </ul>
 */
public final class PerMinuteLimiter {

	static final int MAX_KEYS = 10_000;

	private final int limit;

	private final int maxKeys;

	private final Clock clock;

	private final ConcurrentHashMap<String, Window> windows = new ConcurrentHashMap<>();

	public PerMinuteLimiter(int limit, Clock clock) {
		this(limit, clock, MAX_KEYS);
	}

	/** maxKeys: 기억하는 키 수의 상한 (키가 IP·기사처럼 곱으로 늘 때 크게) */
	public PerMinuteLimiter(int limit, Clock clock, int maxKeys) {
		if (limit < 1 || maxKeys < 1) {
			throw new IllegalArgumentException("limit and maxKeys must be 1 or more");
		}
		this.limit = limit;
		this.maxKeys = maxKeys;
		this.clock = clock;
	}

	/** 이번 1분 창에서 이 키의 limit번째까지 true, 그 뒤는 false */
	public boolean tryAcquire(String key) {
		long minute = Math.floorDiv(clock.millis(), 60_000L);
		if (windows.size() > maxKeys) {
			windows.values().removeIf((w) -> w.minute != minute);
			if (windows.size() > maxKeys) {
				windows.clear();
			}
		}
		Window window = windows.compute(key, (k, old) -> (old == null || old.minute != minute) ? new Window(minute) : old);
		return window.count.incrementAndGet() <= limit;
	}

	int keys() {
		return windows.size();
	}

	private static final class Window {

		final long minute;

		final AtomicInteger count = new AtomicInteger();

		Window(long minute) {
			this.minute = minute;
		}

	}

}
