package com.eplprematch.backend.meta;

import java.time.Instant;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface CollectionRunRepository extends JpaRepository<CollectionRun, Long> {

	/**
	 * 기록이 있는 모든 소스와 마지막으로 정상 확인한 시각 = success 또는 partial(V7) 실행의 마지막 종료 시각 (없으면 null).
	 * 넣은 행이 0개인 실행도 포함하므로 데이터가 마지막으로 바뀐 시각은 아니다.
	 * status는 문자열로 읽으므로 새 상태 값이 생겨도 읽기는 실패하지 않는다
	 */
	@Query("""
			select r.source as source,
			       max(case when r.status in ('success', 'partial') then r.finishedAt end) as lastSuccessAt
			from CollectionRun r group by r.source order by r.source
			""")
	List<SourceFreshness> lastSuccessBySource();

	interface SourceFreshness {

		String getSource();

		Instant getLastSuccessAt();

	}

}
