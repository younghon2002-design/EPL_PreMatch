package com.eplprematch.backend.prediction;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/**
 * 팀원 모델 결과 (9-a, frontend/API_PROPOSAL.md 3절 모양). 종류마다 적재된 가장 늦은 결과의 payload를 그대로 주고
 * generatedAt(파일 이름의 계산 시각, 초까지)을 더한다. 성적은 basis "replay"(팀원이 경기 전 예측을 다시 계산한 재현 성적)도 더한다.
 * 실전 성적은 /api/predictions/accuracy(basis "live"). 적재된 것이 없으면 404.
 * conventions의 '응답 record를 따로 둔다'의 예외: 모양을 팀원 파일이 정하므로 jsonb를 그대로 내보낸다.
 */
@RestController
class ModelResultController {

	static final String REPLAY = "replay";

	private final ModelResultRepository results;

	ModelResultController(ModelResultRepository results) {
		this.results = results;
	}

	@GetMapping("/api/ratings")
	JsonNode ratings() {
		return latest("ratings", null);
	}

	@GetMapping("/api/simulation")
	JsonNode simulation() {
		return latest("simulation", null);
	}

	@GetMapping("/api/predictions/performance")
	JsonNode performance() {
		return latest("performance", REPLAY);
	}

	private JsonNode latest(String kind, String basis) {
		ModelResult result = results.findFirstByKindOrderByGeneratedAtDescModelVersionAsc(kind)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "No " + kind + " result loaded yet"));
		if (!(result.getPayload() instanceof ObjectNode payload)) {
			return result.getPayload();
		}
		ObjectNode body = payload.deepCopy();
		body.put("generatedAt", result.getGeneratedAt().toString());
		if (basis != null) {
			body.put("basis", basis);
		}
		return body;
	}

}
