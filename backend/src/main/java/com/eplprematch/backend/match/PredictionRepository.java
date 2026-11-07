package com.eplprematch.backend.match;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface PredictionRepository extends JpaRepository<Prediction, Prediction.Key> {

	/**
	 * 인정되는 예측 행만: 킥오프 전에 계산된 행(predicted_at < kickoff_at, 기획서 5절 예측 확정 시점). 조건은 DB에서 건다. 저장된 행은
	 * predicted_at <= 지금이므로 아직 킥오프 전인 경기는 모든 행이 이 조건을 만족한다.
	 */
	@Query("""
			select p from Prediction p join Match m on m.matchId = p.matchId
			where p.matchId in :matchIds and p.modelVersion in :modelVersions
			  and p.predictedAt < m.kickoffAt
			""")
	List<Prediction> findCountable(Collection<Integer> matchIds, Collection<String> modelVersions);

}
