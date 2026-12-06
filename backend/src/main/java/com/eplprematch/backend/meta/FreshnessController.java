package com.eplprematch.backend.meta;

import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.eplprematch.backend.meta.LastRunQuery.LastRun;

@RestController
class FreshnessController {

	/**
	 * oldestSuccessAt 계산에서 빼는 소스(9-a). model-batch(팀원 모델 결과)는 팀원이 배치를 하루 쉬면 오래되므로, 이것 때문에
	 * 사이트 전체가 '오래된 데이터'로 보이지 않게 한다. load-ratings(V17 선수 평점 백필)는 배포 때 한 번 손으로 돌리는 실행이라
	 * 그 뒤로 계속 오래된다. items에는 그대로 있다
	 */
	static final Set<String> NOT_IN_OLDEST = Set.of("model-batch", "load-ratings");

	private final CollectionRunRepository runs;

	private final LastRunQuery lastRuns;

	FreshnessController(CollectionRunRepository runs, LastRunQuery lastRuns) {
		this.runs = runs;
		this.lastRuns = lastRuns;
	}

	/**
	 * lastSuccessAt은 마지막으로 정상 확인한 시각 = success·partial 실행의 마지막 종료 시각(0행 실행 포함). lastStatus는 원본 종류별 마지막 실행 중 가장 나쁜
	 * 상태(LastRunQuery), lastRunAt은 마지막으로 끝난 실행의 종료 시각(끝난 실행이 없으면 둘 다 null). oldestSuccessAt은
	 * lastSuccessAt이 있는 소스들 중 가장 오래된 값 (하나도 없으면 null). NOT_IN_OLDEST 소스는 oldestSuccessAt에서만 뺀다
	 */
	@GetMapping("/api/meta/freshness")
	Freshness freshness() {
		Map<String, LastRun> last = lastRuns.bySource();
		List<Item> items = runs.lastSuccessBySource().stream().map((r) -> {
			LastRun run = last.get(r.getSource());
			return new Item(r.getSource(), r.getLastSuccessAt(), (run != null) ? run.status() : null,
					(run != null) ? run.finishedAt() : null);
		}).toList();
		return new Freshness(items, oldest(items));
	}

	static Instant oldest(List<Item> items) {
		return items.stream()
			.filter((item) -> !NOT_IN_OLDEST.contains(item.source()))
			.map(Item::lastSuccessAt)
			.filter(Objects::nonNull)
			.min(Comparator.naturalOrder())
			.orElse(null);
	}

	record Freshness(List<Item> items, Instant oldestSuccessAt) {

	}

	record Item(String source, Instant lastSuccessAt, String lastStatus, Instant lastRunAt) {

	}

}
