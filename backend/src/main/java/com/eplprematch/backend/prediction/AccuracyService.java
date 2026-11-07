package com.eplprematch.backend.prediction;

import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.match.DisplayPredictionService;
import com.eplprematch.backend.match.Match;
import com.eplprematch.backend.match.MatchRepository;
import com.eplprematch.backend.match.Outcome;
import com.eplprematch.backend.match.Prediction;
import com.eplprematch.backend.match.PredictionRepository;
import com.eplprematch.backend.prediction.Accuracy.Hits;
import com.eplprematch.backend.prediction.Accuracy.LogLoss;
import com.eplprematch.backend.prediction.Accuracy.VsFans;
import com.eplprematch.backend.vote.VoteCount;
import com.eplprematch.backend.vote.VoteCountRepository;

/**
 * 모델 성적 계산 (기획서 5·6절). 조회 때마다 현재 시즌 종료 경기·예측·투표를 한 번씩 읽어 계산한다 (쿼리 3번).
 * 표시용 예측과 달리 기준선으로 대신하지 않는다. 킥오프 후에 계산된 예측 행은 대상에서 빠진다.
 */
@Service
public class AccuracyService {

	public static final String BASELINE = DisplayPredictionService.BASELINE;

	/** 실제 결과에 준 확률이 이보다 작으면 이 값으로 잘라 -ln이 무한대가 되지 않게 한다 */
	static final double MIN_PROBABILITY = 1e-6;

	private final MatchRepository matches;

	private final PredictionRepository predictions;

	private final VoteCountRepository votes;

	private final AppProperties app;

	AccuracyService(MatchRepository matches, PredictionRepository predictions, VoteCountRepository votes,
			AppProperties app) {
		this.matches = matches;
		this.predictions = predictions;
		this.votes = votes;
		this.app = app;
	}

	public Accuracy seasonAccuracy() {
		String model = app.prediction().modelVersion();
		List<Match> finished = matches.findBySeasonAndStatus((short) app.season(), "FINISHED");
		List<Integer> ids = finished.stream().map(Match::getMatchId).toList();
		Map<String, Prediction> byKey = new HashMap<>();
		Map<Integer, VoteCount> voteByMatch = Map.of();
		if (!ids.isEmpty()) {
			// 인정되는 행만 (킥오프 후 계산된 행은 DB에서 뺀다). 기준선으로 대신하지 않고 설정 모델·기준선 각각 집계
			predictions.findCountable(ids, DisplayPredictionService.withBaseline(model), Instant.now())
				.forEach((p) -> byKey.put(key(p.getMatchId(), p.getModelVersion()), p));
			voteByMatch = votes.findAllById(ids)
				.stream()
				.collect(Collectors.toMap(VoteCount::getMatchId, Function.identity()));
		}
		List<Sample> samples = new ArrayList<>();
		for (Match m : finished) {
			Outcome actual = Outcome.of(m.getHomeScore(), m.getAwayScore());
			if (actual == null) {
				continue;
			}
			VoteCount v = voteByMatch.get(m.getMatchId());
			samples.add(new Sample(actual, probs(byKey.get(key(m.getMatchId(), model))),
					probs(byKey.get(key(m.getMatchId(), BASELINE))), (v != null) ? v.getHome() : 0,
					(v != null) ? v.getDraw() : 0, (v != null) ? v.getAway() : 0));
		}
		return evaluate(model, app.season(), samples);
	}

	/** 계산 본체. DB 없이 테스트할 수 있게 분리했다 */
	static Accuracy evaluate(String model, int season, List<Sample> samples) {
		boolean modelIsBaseline = BASELINE.equals(model);
		int count = 0;
		int hits = 0;
		double modelLoss = 0;
		double baselineLoss = 0;
		int fanCount = 0;
		int aiHitsVsFans = 0;
		int fanHits = 0;
		for (Sample s : samples) {
			if (s.model() == null) {
				continue;
			}
			boolean aiHit = s.model().mostLikely() == s.actual();
			// 모델 성적: 화면 모델과 기준선 예측이 모두 있는 경기 (화면 모델이 기준선이면 그 하나)
			if (s.baseline() != null) {
				count++;
				hits += aiHit ? 1 : 0;
				modelLoss += logLossTerm(s.model().of(s.actual()));
				baselineLoss += logLossTerm(s.baseline().of(s.actual()));
			}
			// AI vs 팬: 화면 모델 예측 있음, 1표 이상, 최다 득표 동률 아님
			String fan = Outcome.fanPick(s.home(), s.draw(), s.away());
			if (fan != null && !Outcome.SPLIT.equals(fan)) {
				fanCount++;
				aiHitsVsFans += aiHit ? 1 : 0;
				fanHits += fan.equals(s.actual().name()) ? 1 : 0;
			}
		}
		Double modelMean = (count > 0) ? modelLoss / count : null;
		Double baselineMean = (count > 0) ? baselineLoss / count : null;
		Boolean better = (count > 0 && !modelIsBaseline) ? modelMean < baselineMean : null;
		return new Accuracy(model, BASELINE, season, new Hits(count, hits, rate(hits, count)),
				new LogLoss(modelMean, baselineMean, better),
				new VsFans(fanCount, aiHitsVsFans, rate(aiHitsVsFans, fanCount), fanHits, rate(fanHits, fanCount)));
	}

	static double logLossTerm(double probability) {
		return -Math.log(Math.max(probability, MIN_PROBABILITY));
	}

	private static Double rate(int hits, int count) {
		return (count > 0) ? (double) hits / count : null;
	}

	private static String key(Integer matchId, String modelVersion) {
		return matchId + "|" + modelVersion;
	}

	private static Probs probs(Prediction p) {
		return (p != null) ? new Probs(p.getPHome().doubleValue(), p.getPDraw().doubleValue(),
				p.getPAway().doubleValue(), Outcome.mostLikely(p)) : null;
	}

	/** 한 경기의 실제 결과, 두 모델 확률(없으면 null), 투표 수 */
	record Sample(Outcome actual, Probs model, Probs baseline, int home, int draw, int away) {

	}

	record Probs(double home, double draw, double away, Outcome mostLikely) {

		double of(Outcome outcome) {
			return switch (outcome) {
				case HOME -> this.home;
				case DRAW -> this.draw;
				case AWAY -> this.away;
			};
		}

	}

}
