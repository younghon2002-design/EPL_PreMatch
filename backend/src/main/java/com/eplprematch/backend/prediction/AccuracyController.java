package com.eplprematch.backend.prediction;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
class AccuracyController {

	private final AccuracyService accuracy;

	AccuracyController(AccuracyService accuracy) {
		this.accuracy = accuracy;
	}

	@GetMapping("/api/predictions/accuracy")
	Accuracy accuracy() {
		return accuracy.seasonAccuracy();
	}

}
