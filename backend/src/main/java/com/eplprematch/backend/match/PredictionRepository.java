package com.eplprematch.backend.match;

import java.time.Instant;
import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface PredictionRepository extends JpaRepository<Prediction, Prediction.Key> {

	/**
	 * 인정되는 예측 행만 (기획서 5절 예측 확정 시점). 킥오프가 지난 경기(kickoff_at <= now)는 킥오프 전에 계산된 행(predicted_at <
	 * kickoff_at)만, 아직 킥오프 전인 경기는 모든 행. 조건은 DB에서 건다.
	 */
	@Query("""
			select p from Prediction p join Match m on m.matchId = p.matchId
			where p.matchId in :matchIds and p.modelVersion in :modelVersions
			  and (m.kickoffAt > :now or p.predictedAt < m.kickoffAt)
			""")
	List<Prediction> findCountable(Collection<Integer> matchIds, Collection<String> modelVersions, Instant now);

}
