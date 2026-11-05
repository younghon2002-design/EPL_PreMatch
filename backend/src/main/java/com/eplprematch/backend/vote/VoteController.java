package com.eplprematch.backend.vote;

import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
class VoteController {

	private final VoteService votes;

	VoteController(VoteService votes) {
		this.votes = votes;
	}

	/** body {"choice":"HOME"|"DRAW"|"AWAY"}. 없는 경기 404, 잘못된 선택 400, 마감된 경기 409 */
	@PostMapping("/api/matches/{id}/vote")
	VoteTotals vote(@PathVariable int id, @RequestBody VoteRequest request) {
		return votes.vote(id, request.choice());
	}

	record VoteRequest(String choice) {

	}

}
