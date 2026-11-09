package com.eplprematch.backend.meta;

import java.time.Instant;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.eplprematch.backend.meta.CollectionRunRepository.LastRun;

@RestController
class FreshnessController {

	private final CollectionRunRepository runs;

	FreshnessController(CollectionRunRepository runs) {
		this.runs = runs;
	}

	/**
	 * lastSuccessAt은 데이터가 들어간 마지막 실행(success·partial)의 종료 시각, lastStatus·lastRunAt은 마지막으로 끝난 실행의 상태와
	 * 종료 시각(끝난 실행이 없으면 null). oldestSuccessAt은 lastSuccessAt이 있는 소스들 중 가장 오래된 값 (하나도 없으면 null)
	 */
	@GetMapping("/api/meta/freshness")
	Freshness freshness() {
		Map<String, LastRun> lastRuns = new HashMap<>();
		for (LastRun r : runs.lastFinishedRunBySource()) {
			lastRuns.putIfAbsent(r.getSource(), r);
		}
		List<Item> items = runs.lastSuccessBySource().stream().map((r) -> {
			LastRun last = lastRuns.get(r.getSource());
			return new Item(r.getSource(), r.getLastSuccessAt(), (last != null) ? last.getStatus() : null,
					(last != null) ? last.getFinishedAt() : null);
		}).toList();
		Instant oldest = items.stream()
			.map(Item::lastSuccessAt)
			.filter(Objects::nonNull)
			.min(Comparator.naturalOrder())
			.orElse(null);
		return new Freshness(items, oldest);
	}

	record Freshness(List<Item> items, Instant oldestSuccessAt) {

	}

	record Item(String source, Instant lastSuccessAt, String lastStatus, Instant lastRunAt) {

	}

}
