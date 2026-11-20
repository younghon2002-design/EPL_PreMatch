package com.eplprematch.backend.prediction;

import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

public interface ModelResultRepository extends JpaRepository<ModelResult, ModelResult.Key> {

	/** 그 종류에서 계산 시각이 가장 늦은 결과. 같으면 모델 버전 순(모델 버전으로 거르지 않는다: 전환 전에도 팀원 결과를 보인다) */
	Optional<ModelResult> findFirstByKindOrderByGeneratedAtDescModelVersionAsc(String kind);

}
