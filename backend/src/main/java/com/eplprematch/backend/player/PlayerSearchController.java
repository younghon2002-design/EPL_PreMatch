package com.eplprematch.backend.player;

import java.util.List;
import java.util.Map;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.common.ItemsResponse;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 검색창의 선수 검색 (12-09). 규칙은 {@link PlayerSearch}. 오류 문구에는 검색어 원문을 넣지 않고 길이만 넣는다(로그·응답에 남지 않게).
 */
@RestController
class PlayerSearchController {

	static final int MAX_QUERY = 50;

	private final PlayerSearch search;

	private final TeamDirectory teams;

	PlayerSearchController(PlayerSearch search, TeamDirectory teams) {
		this.search = search;
		this.teams = teams;
	}

	record Item(Integer id, String webName, String nameKo, String position, TeamSummary team, String photoUrl) {
	}

	/** q: 앞뒤 공백을 뺀 1~50자. 공백·구분 기호만 있으면 400 */
	@GetMapping("/api/players/search")
	ItemsResponse<Item> search(@RequestParam String q) {
		String stripped = q.strip();
		int length = stripped.codePointCount(0, stripped.length());
		if (length > MAX_QUERY) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
					"q must be 1 to " + MAX_QUERY + " characters (got " + length + ")");
		}
		String query = SearchText.normalize(stripped);
		if (query.isEmpty()) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "q must contain a letter or digit");
		}
		Map<Integer, TeamSummary> teamById = teams.byId();
		List<Item> items = search.find(query)
			.stream()
			.map((h) -> new Item(h.id(), h.webName(), h.nameKo(), h.position(), teamById.get(h.teamId()),
					PlayerPhoto.url(h.apifootballId())))
			.toList();
		return new ItemsResponse<>(items);
	}

}
