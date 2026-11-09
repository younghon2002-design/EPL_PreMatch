package com.eplprematch.backend.meta;

import java.time.Instant;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface CollectionRunRepository extends JpaRepository<CollectionRun, Long> {

	/**
	 * 기록이 있는 모든 소스와 마지막으로 데이터가 들어간 시각 = success 또는 partial(V7) 실행의 마지막 종료 시각 (없으면 null).
	 * status는 문자열로 읽으므로 새 상태 값이 생겨도 읽기는 실패하지 않는다
	 */
	@Query("""
			select r.source as source,
			       max(case when r.status in ('success', 'partial') then r.finishedAt end) as lastSuccessAt
			from CollectionRun r group by r.source order by r.source
			""")
	List<SourceFreshness> lastSuccessBySource();

	/** 소스별 마지막으로 끝난 실행 (끝난 시각이 같은 실행이 둘이면 둘 다 나온다. 아직 끝난 실행이 없는 소스는 없다) */
	@Query("""
			select r.source as source, r.status as status, r.finishedAt as finishedAt from CollectionRun r
			where r.finishedAt = (select max(r2.finishedAt) from CollectionRun r2 where r2.source = r.source)
			order by r.source, r.runId desc
			""")
	List<LastRun> lastFinishedRunBySource();

	interface SourceFreshness {

		String getSource();

		Instant getLastSuccessAt();

	}

	interface LastRun {

		String getSource();

		String getStatus();

		Instant getFinishedAt();

	}

}
