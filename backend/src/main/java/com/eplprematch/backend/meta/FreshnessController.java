package com.eplprematch.backend.meta;

import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.Objects;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
class FreshnessController {

	private final CollectionRunRepository runs;

	FreshnessController(CollectionRunRepository runs) {
		this.runs = runs;
	}

	/** oldestSuccessAt은 성공 기록이 있는 소스들의 마지막 성공 시각 중 가장 오래된 값 (하나도 없으면 null) */
	@GetMapping("/api/meta/freshness")
	Freshness freshness() {
		List<Item> items = runs.lastSuccessBySource()
			.stream()
			.map((r) -> new Item(r.getSource(), r.getLastSuccessAt()))
			.toList();
		Instant oldest = items.stream()
			.map(Item::lastSuccessAt)
			.filter(Objects::nonNull)
			.min(Comparator.naturalOrder())
			.orElse(null);
		return new Freshness(items, oldest);
	}

	record Freshness(List<Item> items, Instant oldestSuccessAt) {

	}

	record Item(String source, Instant lastSuccessAt) {

	}

}
