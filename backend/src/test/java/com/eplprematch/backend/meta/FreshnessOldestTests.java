package com.eplprematch.backend.meta;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.eplprematch.backend.meta.FreshnessController.Item;

// 9-a: oldestSuccessAt은 model-batch(팀원 모델 결과)를 빼고 계산한다 (DB 없이)
class FreshnessOldestTests {

	private static Item item(String source, String lastSuccessAt) {
		return new Item(source, lastSuccessAt == null ? null : Instant.parse(lastSuccessAt), "success", null);
	}

	@Test
	void modelBatchIsLeftOutOfTheOldest() {
		List<Item> items = List.of(item("model-batch", "2026-11-01T00:00:00Z"), item("collect-fpl", "2026-11-20T01:00:00Z"),
				item("collect-football-data", "2026-11-19T01:00:00Z"));
		assertThat(FreshnessController.oldest(items)).isEqualTo(Instant.parse("2026-11-19T01:00:00Z"));
	}

	@Test
	void theOneOffRatingsBackfillIsLeftOutOfTheOldest() {
		// V17: load-ratings는 배포 때 한 번 돌리는 평점 백필 기록이다
		List<Item> items = List.of(item("load-ratings", "2026-12-05T00:00:00Z"),
				item("collect-fpl", "2026-12-20T01:00:00Z"));
		assertThat(FreshnessController.oldest(items)).isEqualTo(Instant.parse("2026-12-20T01:00:00Z"));
	}

	@Test
	void onlyModelBatchMeansNoOldest() {
		assertThat(FreshnessController.oldest(List.of(item("model-batch", "2026-11-01T00:00:00Z")))).isNull();
		assertThat(FreshnessController.oldest(List.of(item("collect-fpl", null)))).isNull();
	}

}
