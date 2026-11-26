package com.eplprematch.backend.news;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

/**
 * GET /api/news?team=&sort=&q=&page=&size= (conventions). team·sort·q·page·size는 함께 쓸 수 있다.
 * <ul>
 * <li>sort: latest(기본, 발행 최신순) | views(최근 7일 발행 기사만, 조회 수 많은 순, 11-27). 그 밖은 400</li>
 * <li>q: 앞뒤 공백을 뺀 2~50자. title·titleKo·summaryKo 부분 일치(대소문자 무시, %·_는 글자 그대로). 주면 빈 값도 400</li>
 * </ul>
 */
@RestController
class NewsController {

	static final int MAX_SIZE = 50;

	static final int MIN_QUERY = 2;

	static final int MAX_QUERY = 50;

	private final NewsSearch search;

	private final TeamDirectory teams;

	NewsController(NewsSearch search, TeamDirectory teams) {
		this.search = search;
		this.teams = teams;
	}

	/** page는 0부터 시작한다 */
	@GetMapping("/api/news")
	Page list(@RequestParam(required = false) Integer team, @RequestParam(defaultValue = "latest") String sort,
			@RequestParam(required = false) String q, @RequestParam(defaultValue = "0") int page,
			@RequestParam(defaultValue = "20") int size) {
		if (page < 0) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "page must be 0 or greater");
		}
		if (size < 1 || size > MAX_SIZE) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "size must be between 1 and " + MAX_SIZE);
		}
		NewsSearch.Sort order = switch (sort) {
			case "latest" -> NewsSearch.Sort.LATEST;
			case "views" -> NewsSearch.Sort.VIEWS;
			default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "sort must be latest or views");
		};
		String query = null;
		if (q != null) {
			query = q.strip();
			int length = query.codePointCount(0, query.length());
			if (length < MIN_QUERY || length > MAX_QUERY) {
				throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
						"q must be " + MIN_QUERY + " to " + MAX_QUERY + " characters");
			}
		}
		// 한 건 더 읽어 다음 페이지가 있는지 판단한다 (count 쿼리 없이)
		long offset = (long) page * size;
		List<NewsSearch.Row> rows = search.find(team, order, query, size + 1, offset);
		boolean hasNext = rows.size() > size;
		Map<Integer, TeamSummary> teamById = teams.byId();
		List<Item> items = rows.stream()
			.limit(size)
			.map((a) -> new Item(a.id(), a.source(),
					a.teamIds().stream().map(teamById::get).filter(Objects::nonNull).toList(), a.title(), a.titleKo(),
					a.summaryKo(), a.url(), a.thumbnailUrl(), a.clickCount(), a.publishedAt()))
			.toList();
		return new Page(items, page, size, hasNext);
	}

	record Page(List<Item> items, int page, int size, boolean hasNext) {

	}

	/**
	 * thumbnailUrl: 원 매체 서버의 사진 주소 (V10, 없으면 null. 사진은 우리가 받거나 옮기지 않는다).
	 * clickCount: 조회 수 (V10, POST /api/news/{id}/click이 늘린다)
	 */
	record Item(String id, String source, List<TeamSummary> teams, String title, String titleKo, String summaryKo,
			String url, String thumbnailUrl, int clickCount, Instant publishedAt) {

	}

}
