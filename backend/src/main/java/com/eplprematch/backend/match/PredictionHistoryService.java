package com.eplprematch.backend.match;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

import org.springframework.stereotype.Service;

/**
 * 경기 상세 predictionHistory (9-a). 실제로 보인 확률(match.prediction)의 모델 이력에서 확률이 바뀐 시점만 준다.
 * <ul>
 * <li>모델: match.prediction.modelVersion (설정 모델 행이 없어 기준선이 보였으면 기준선 이력). 예측이 없으면 []</li>
 * <li>인정되는 행만(predicted_at &lt; kickoff_at), 계산 시각 오름차순</li>
 * <li>바로 앞 행과 확률 셋이 같으면 접는다(앞 행이 남는다). 팀원 모델은 모든 계산이 저장되므로 같은 값이 이어진다</li>
 * <li>reason: 첫 행 FIRST, 나머지 UPDATE (저장하지 않고 여기서 정한다. 문구는 프론트가 정한다)</li>
 * </ul>
 * 팀원 모델의 match.prediction은 킥오프 전 마지막 계산이라, 마지막 이력의 predictedAt이 그보다 이를 수 있다(확률은 같다).
 */
@Service
public class PredictionHistoryService {

	public static final String FIRST = "FIRST";

	public static final String UPDATE = "UPDATE";

	private final PredictionHistoryRepository history;

	PredictionHistoryService(PredictionHistoryRepository history) {
		this.history = history;
	}

	public List<Point> forMatch(int matchId, DisplayPrediction shown) {
		if (shown == null) {
			return List.of();
		}
		return collapse(history.findCountable(matchId, shown.modelVersion()));
	}

	static List<Point> collapse(List<PredictionHistory> rows) {
		List<Point> points = new ArrayList<>();
		PredictionHistory previous = null;
		for (PredictionHistory row : rows) {
			if (previous != null && same(previous.getPHome(), row.getPHome()) && same(previous.getPDraw(), row.getPDraw())
					&& same(previous.getPAway(), row.getPAway())) {
				continue;
			}
			points.add(new Point(row.getPredictedAt(), row.getPHome(), row.getPDraw(), row.getPAway(),
					points.isEmpty() ? FIRST : UPDATE));
			previous = row;
		}
		return points;
	}

	private static boolean same(BigDecimal a, BigDecimal b) {
		return a.compareTo(b) == 0;
	}

	/** 이력 한 점. reason은 FIRST·UPDATE */
	public record Point(Instant predictedAt, BigDecimal pHome, BigDecimal pDraw, BigDecimal pAway, String reason) {

	}

}
