package com.eplprematch.backend.match;

import java.time.LocalDate;

import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.format.annotation.DateTimeFormat.ISO;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.common.ItemsResponse;

@RestController
class MatchController {

	private final MatchService matches;

	MatchController(MatchService matches) {
		this.matches = matches;
	}

	@GetMapping("/api/matches")
	ItemsResponse<MatchSummary> list(@RequestParam(required = false) @DateTimeFormat(iso = ISO.DATE) LocalDate from,
			@RequestParam(required = false) @DateTimeFormat(iso = ISO.DATE) LocalDate to,
			@RequestParam(required = false) Integer team, @RequestParam(required = false) Integer matchday) {
		if (from != null && to != null && from.isAfter(to)) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "from must not be after to");
		}
		if (matchday != null && matchday < 1) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "matchday must be 1 or greater");
		}
		return new ItemsResponse<>(matches.search(from, to, team, matchday));
	}

}
