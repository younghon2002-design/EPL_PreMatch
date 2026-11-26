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

@RestController
class NewsController {

	static final int MAX_SIZE = 50;

	private final NewsArticleRepository articles;

	private final TeamDirectory teams;

	NewsController(NewsArticleRepository articles, TeamDirectory teams) {
		this.articles = articles;
		this.teams = teams;
	}

	/** page는 0부터 시작한다 */
	@GetMapping("/api/news")
	Page list(@RequestParam(required = false) Integer team, @RequestParam(defaultValue = "0") int page,
			@RequestParam(defaultValue = "20") int size) {
		if (page < 0) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "page must be 0 or greater");
		}
		if (size < 1 || size > MAX_SIZE) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "size must be between 1 and " + MAX_SIZE);
		}
		// 한 건 더 읽어 다음 페이지가 있는지 판단한다 (count 쿼리 없이)
		long offset = (long) page * size;
		List<NewsArticle> rows = (team != null) ? articles.findPageByTeam(team, size + 1, offset)
				: articles.findPage(size + 1, offset);
		boolean hasNext = rows.size() > size;
		Map<Integer, TeamSummary> teamById = teams.byId();
		List<Item> items = rows.stream()
			.limit(size)
			.map((a) -> new Item(a.getArticleId(), a.getSource(),
					a.getTeamIds().stream().map(teamById::get).filter(Objects::nonNull).toList(), a.getTitle(),
					a.getTitleKo(), a.getSummaryKo(), a.getUrl(), a.getThumbnailUrl(), a.getPublishedAt()))
			.toList();
		return new Page(items, page, size, hasNext);
	}

	record Page(List<Item> items, int page, int size, boolean hasNext) {

	}

	/** thumbnailUrl: 원 매체 서버의 사진 주소 (V10, 없으면 null. 사진은 우리가 받거나 옮기지 않는다) */
	record Item(String id, String source, List<TeamSummary> teams, String title, String titleKo, String summaryKo,
			String url, String thumbnailUrl, Instant publishedAt) {

	}

}
