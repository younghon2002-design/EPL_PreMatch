package com.eplprematch.backend.match;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

public interface PredictionRepository extends JpaRepository<Prediction, Prediction.Key> {

	List<Prediction> findByModelVersionAndMatchIdIn(String modelVersion, Collection<Integer> matchIds);

	List<Prediction> findByModelVersionInAndMatchIdIn(Collection<String> modelVersions, Collection<Integer> matchIds);

}
