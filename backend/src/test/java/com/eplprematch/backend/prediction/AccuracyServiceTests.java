package com.eplprematch.backend.prediction;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

import java.math.BigDecimal;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.eplprematch.backend.match.Outcome;
import com.eplprematch.backend.prediction.AccuracyService.Probs;
import com.eplprematch.backend.prediction.AccuracyService.Sample;

// DB 없이 계산 규칙만 확인한다
class AccuracyServiceTests {

	private static Probs probs(double h, double d, double a) {
		return new Probs(h, d, a, Outcome.mostLikely(BigDecimal.valueOf(h), BigDecimal.valueOf(d), BigDecimal.valueOf(a)));
	}

	@Test
	void logLossClampsTinyProbabilitiesAtOneMillionth() {
		double clamped = -Math.log(1e-6);
		assertThat(AccuracyService.logLossTerm(0.0)).isEqualTo(clamped);
		assertThat(AccuracyService.logLossTerm(1e-9)).isEqualTo(clamped);
		assertThat(AccuracyService.logLossTerm(1e-6)).isEqualTo(clamped);
		assertThat(AccuracyService.logLossTerm(0.5)).isCloseTo(Math.log(2), within(1e-15));
	}

	@Test
	void zeroProbabilityOnActualResultStaysFinite() {
		// 실제 AWAY에 0을 준 모델: -ln(1e-6) ≈ 13.8155, 기준선은 -ln(0.25)
		Accuracy a = AccuracyService.evaluate("logreg-v1", 2026,
				List.of(new Sample(Outcome.AWAY, probs(0.6, 0.4, 0.0), probs(0.5, 0.25, 0.25), 0, 0, 0)));
		assertThat(a.logLoss().model()).isCloseTo(13.815510557964274, within(1e-12));
		assertThat(a.logLoss().baseline()).isCloseTo(-Math.log(0.25), within(1e-12));
		assertThat(a.logLoss().betterThanBaseline()).isFalse();
		assertThat(a.accuracy().hits()).isZero();
	}

	@Test
	void noTargetMatchesGivesNullRatesAndLogLoss() {
		Accuracy a = AccuracyService.evaluate("logreg-v1", 2026,
				List.of(new Sample(Outcome.HOME, probs(0.5, 0.3, 0.2), null, 3, 0, 1)));
		// 기준선이 없어 모델 성적 대상은 0, 팬 비교 대상은 1
		assertThat(a.accuracy().matchCount()).isZero();
		assertThat(a.accuracy().rate()).isNull();
		assertThat(a.logLoss().model()).isNull();
		assertThat(a.logLoss().baseline()).isNull();
		assertThat(a.logLoss().betterThanBaseline()).isNull();
		assertThat(a.vsFans().matchCount()).isEqualTo(1);

		Accuracy empty = AccuracyService.evaluate("elo-baseline-v1", 2026, List.of());
		assertThat(empty.vsFans().matchCount()).isZero();
		assertThat(empty.vsFans().aiRate()).isNull();
		assertThat(empty.vsFans().fanRate()).isNull();
	}

	@Test
	void mostLikelyTieAndFanPickRules() {
		BigDecimal p35 = new BigDecimal("0.3500");
		assertThat(Outcome.mostLikely(p35, new BigDecimal("0.3000"), p35)).isEqualTo(Outcome.HOME);
		assertThat(Outcome.mostLikely(new BigDecimal("0.3"), new BigDecimal("0.4"), new BigDecimal("0.4")))
			.isEqualTo(Outcome.DRAW);
		assertThat(Outcome.fanPick(0, 0, 0)).isNull();
		assertThat(Outcome.fanPick(6, 1, 6)).isEqualTo("SPLIT");
		assertThat(Outcome.fanPick(1, 2, 0)).isEqualTo("DRAW");
		assertThat(Outcome.of((short) 1, (short) 1)).isEqualTo(Outcome.DRAW);
		assertThat(Outcome.of(null, (short) 1)).isNull();
	}

}
