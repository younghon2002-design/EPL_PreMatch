package com.eplprematch.backend.game;

import java.util.function.LongSupplier;
import java.util.function.Supplier;

/**
 * 값 하나를 ttl 동안 기억하는 서버별 캐시 (GameReadCache). ttl이 0 이하면 기억하지 않고 늘 다시 읽는다(테스트). 만료되면 한 스레드만
 * 다시 읽고 같은 순간의 다른 스레드는 그 값을 기다린다(만료 순간 요청이 몰려도 DB를 한 번만 읽는다). 읽다가 예외가 나면 기억하지 않는다.
 */
final class TtlCache<T> {

	private record Entry<T>(T value, long loadedAtMillis) {
	}

	private final long ttlMillis;

	private final LongSupplier millis;

	private final Supplier<T> loader;

	private volatile Entry<T> entry;

	TtlCache(long ttlMillis, LongSupplier millis, Supplier<T> loader) {
		this.ttlMillis = ttlMillis;
		this.millis = millis;
		this.loader = loader;
	}

	T get() {
		if (ttlMillis <= 0) {
			return loader.get();
		}
		Entry<T> e = entry;
		if (fresh(e)) {
			return e.value();
		}
		synchronized (this) {
			e = entry;
			if (fresh(e)) {
				return e.value();
			}
			T value = loader.get();
			entry = new Entry<>(value, millis.getAsLong());
			return value;
		}
	}

	private boolean fresh(Entry<T> e) {
		return e != null && millis.getAsLong() - e.loadedAtMillis() < ttlMillis;
	}

}
