package com.eplprematch.backend.meta;

import java.time.Instant;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface CollectionRunRepository extends JpaRepository<CollectionRun, Long> {

	/** 기록이 있는 모든 소스와 마지막 성공 시각 (성공한 적이 없으면 null) */
	@Query("""
			select r.source as source, max(case when r.status = 'success' then r.finishedAt end) as lastSuccessAt
			from CollectionRun r group by r.source order by r.source
			""")
	List<SourceFreshness> lastSuccessBySource();

	interface SourceFreshness {

		String getSource();

		Instant getLastSuccessAt();

	}

}
