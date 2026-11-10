package com.eplprematch.backend.meta;

import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.eplprematch.backend.meta.LastRunQuery.LastRun;

@RestController
class FreshnessController {

	private final CollectionRunRepository runs;

	private final LastRunQuery lastRuns;

	FreshnessController(CollectionRunRepository runs, LastRunQuery lastRuns) {
		this.runs = runs;
		this.lastRuns = lastRuns;
	}

	/**
	 * lastSuccessAt은 마지막으로 정상 확인한 시각 = success·partial 실행의 마지막 종료 시각(0행 실행 포함). lastStatus는 원본 종류별 마지막 실행 중 가장 나쁜
	 * 상태(LastRunQuery), lastRunAt은 마지막으로 끝난 실행의 종료 시각(끝난 실행이 없으면 둘 다 null). oldestSuccessAt은
	 * lastSuccessAt이 있는 소스들 중 가장 오래된 값 (하나도 없으면 null)
	 */
	@GetMapping("/api/meta/freshness")
	Freshness freshness() {
		Map<String, LastRun> last = lastRuns.bySource();
		List<Item> items = runs.lastSuccessBySource().stream().map((r) -> {
			LastRun run = last.get(r.getSource());
			return new Item(r.getSource(), r.getLastSuccessAt(), (run != null) ? run.status() : null,
					(run != null) ? run.finishedAt() : null);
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
