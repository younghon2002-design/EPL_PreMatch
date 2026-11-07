package com.eplprematch.backend.match;

import java.time.Instant;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.config.AppProperties;

/**
 * 표시용 예측 (기획서 5절 화면 표시). 확률을 내려주는 모든 곳이 이 서비스만 쓴다.
 * <ol>
 * <li>인정되는 행만 본다: 킥오프가 지난 경기는 킥오프 전에 계산된 행만 (PredictionRepository.findCountable)</li>
 * <li>설정 모델(app.prediction.model-version) 행 → 없으면 elo-baseline-v1 행 → 둘 다 없으면 null</li>
 * </ol>
 * 경기 id 묶음을 쿼리 1번으로 조회한다.
 */
@Service
public class DisplayPredictionService {

	public static final String BASELINE = "elo-baseline-v1";

	private final PredictionRepository predictions;

	private final AppProperties app;

	DisplayPredictionService(PredictionRepository predictions, AppProperties app) {
		this.predictions = predictions;
		this.app = app;
	}

	/** 설정 모델과 기준선 버전 (같으면 하나). Set.of는 중복 원소에서 예외가 나므로 쓰지 않는다 */
	public static Set<String> withBaseline(String modelVersion) {
		return new LinkedHashSet<>(List.of(modelVersion, BASELINE));
	}

	/** 경기 id → 표시용 예측. 표시할 예측이 없는 경기는 맵에 없다 */
	public Map<Integer, DisplayPrediction> forMatches(Collection<Integer> matchIds) {
		if (matchIds.isEmpty()) {
			return Map.of();
		}
		String model = app.prediction().modelVersion();
		Map<Integer, Prediction> chosen = new HashMap<>();
		for (Prediction p : predictions.findCountable(matchIds, withBaseline(model), Instant.now())) {
			// 설정 모델 행이 있으면 그것, 없을 때만 기준선 행
			if (model.equals(p.getModelVersion()) || !chosen.containsKey(p.getMatchId())) {
				chosen.put(p.getMatchId(), p);
			}
		}
		Map<Integer, DisplayPrediction> result = new HashMap<>();
		chosen.forEach((id, p) -> result.put(id, DisplayPrediction.from(p)));
		return result;
	}

}
