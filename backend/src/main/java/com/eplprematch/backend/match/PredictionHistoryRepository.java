package com.eplprematch.backend.match;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface PredictionHistoryRepository extends JpaRepository<PredictionHistory, PredictionHistory.Key> {

	/**
	 * 그 경기·모델의 인정되는 이력(킥오프 전에 계산된 행, PredictionRepository.findCountable과 같은 조건), 계산 시각 순.
	 * 킥오프가 앞당겨져 무효가 된 행은 지우지 않고 여기서 거른다.
	 */
	@Query("""
			select h from PredictionHistory h join Match m on m.matchId = h.matchId
			where h.matchId = :matchId and h.modelVersion = :modelVersion and h.predictedAt < m.kickoffAt
			order by h.predictedAt
			""")
	List<PredictionHistory> findCountable(Integer matchId, String modelVersion);

}
