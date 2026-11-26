package com.eplprematch.backend.news;

import java.net.URI;
import java.time.Clock;
import java.util.Locale;
import java.util.regex.Pattern;

import jakarta.servlet.http.HttpServletRequest;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.common.ClientAddress;
import com.eplprematch.backend.common.PerMinuteLimiter;

/**
 * POST /api/news/{id}/click → 204 (11-27 팀원 요청). 조회 수(click_count, V10)를 한 문장으로 1 올린다
 * (UPDATE … SET click_count = click_count + 1: 동시에 눌러도 빠지지 않는다). 누가 눌렀는지·IP는 DB·로그에 남기지 않는다.
 * <ul>
 * <li>Origin 헤더가 있으면 이 사이트(요청의 Host)와 같아야 한다. 다르면 403 (다른 사이트가 숨겨서 부르는 것을 막는다)</li>
 * <li>제한은 두 겹이다(메모리, 서버마다, 11-27 리뷰 C2). IP·기사당 분당 CLICKS_PER_IP_ARTICLE_PER_MINUTE번: 한 사람이 한 기사를
 * 되풀이해 올리는 것을 막는다. IP당 분당 CLICKS_PER_IP_PER_MINUTE번(모든 기사 합): 발표장처럼 여러 사람이 공인 IP 하나를 함께
 * 써도 막히지 않을 만큼 넉넉하게 둔다. 넘으면 429. '같은 브라우저 하루 1회'는 프론트(localStorage)가 맡는다</li>
 * <li>id가 64자 소문자 16진수가 아니면 400, 그런 기사가 없으면 404</li>
 * <li>확인 순서: 403 → 429(IP) → 400 → 429(IP·기사) → 404. 기사 id는 형식을 본 뒤에만 제한 키로 쓴다</li>
 * </ul>
 */
@RestController
class NewsClickController {

	static final int CLICKS_PER_IP_PER_MINUTE = 300;

	static final int CLICKS_PER_IP_ARTICLE_PER_MINUTE = 10;

	/** IP·기사 키의 상한 (IP 하나가 기사 여러 개를 누르면 키도 그만큼 는다) */
	static final int MAX_IP_ARTICLE_KEYS = 50_000;

	private static final Pattern ARTICLE_ID = Pattern.compile("[0-9a-f]{64}");

	private final NewsArticleRepository articles;

	private final PerMinuteLimiter perIp = new PerMinuteLimiter(CLICKS_PER_IP_PER_MINUTE, Clock.systemUTC());

	private final PerMinuteLimiter perIpArticle = new PerMinuteLimiter(CLICKS_PER_IP_ARTICLE_PER_MINUTE, Clock.systemUTC(),
			MAX_IP_ARTICLE_KEYS);

	NewsClickController(NewsArticleRepository articles) {
		this.articles = articles;
	}

	@PostMapping("/api/news/{id}/click")
	ResponseEntity<Void> click(@PathVariable String id, HttpServletRequest request) {
		if (!sameSite(request)) {
			throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Origin is not this site");
		}
		String ip = ClientAddress.of(request);
		if (!perIp.tryAcquire(ip)) {
			throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,
					"More than " + CLICKS_PER_IP_PER_MINUTE + " clicks a minute from this address; try again later");
		}
		if (!ARTICLE_ID.matcher(id).matches()) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "id must be 64 lower-case hex characters");
		}
		if (!perIpArticle.tryAcquire(ip + " " + id)) {
			throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,
					"More than " + CLICKS_PER_IP_ARTICLE_PER_MINUTE + " clicks a minute on this article; try again later");
		}
		if (articles.addClick(id) == 0) {
			throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Article not found");
		}
		return ResponseEntity.noContent().build();
	}

	/** Origin이 없거나, 있으면 그 host:port가 이 요청의 host:port와 같다 (기본 포트 80·443은 뺀다) */
	static boolean sameSite(HttpServletRequest request) {
		String origin = request.getHeader("Origin");
		if (origin == null) {
			return true;
		}
		URI uri;
		try {
			uri = URI.create(origin.trim());
		}
		catch (IllegalArgumentException ex) {
			return false;
		}
		if (uri.getHost() == null || uri.getScheme() == null) {
			return false;  // "null" 등
		}
		String scheme = uri.getScheme().toLowerCase(Locale.ROOT);
		return hostPort(uri.getHost(), uri.getPort(), scheme)
			.equals(hostPort(request.getServerName(), request.getServerPort(), request.getScheme()));
	}

	private static String hostPort(String host, int port, String scheme) {
		boolean standard = port == -1 || ("http".equals(scheme) && port == 80) || ("https".equals(scheme) && port == 443);
		return host.toLowerCase(Locale.ROOT) + (standard ? "" : ":" + port);
	}

}
