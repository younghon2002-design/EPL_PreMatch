package com.eplprematch.backend.news;

import java.sql.Array;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * /api/news 목록 쿼리. 조건을 조합하므로 JPA 고정 쿼리 대신 SQL을 만든다(값은 모두 바인딩 변수).
 * <ul>
 * <li>team: team_ids의 GIN 인덱스를 타도록 = ANY 대신 @> (포함) 연산자</li>
 * <li>q: title·title_ko·summary_ko 부분 일치, 대소문자 무시(ILIKE). %·_·\는 글자 그대로 찾게 이스케이프한다.
 * 기사가 수천 건 규모라 인덱스는 두지 않는다</li>
 * <li>정렬 latest: 발행 시각 최신순 → article_id. views: 최근 7일 발행 기사만, click_count 많은 순 → 발행 시각 → article_id.
 * 마지막 article_id로 순서를 고정해 페이지 사이에 기사가 겹치거나 빠지지 않게 한다</li>
 * </ul>
 */
@Component
class NewsSearch {

	/** sort=views가 보는 기간 (발행 시각, DB now() 기준) */
	static final String VIEWS_WINDOW = "7 days";

	private static final String COLUMNS = "article_id, source, team_ids, title, title_ko, summary_ko, url, thumbnail_url, "
			+ "click_count, published_at";

	private static final RowMapper<Row> ROW = NewsSearch::row;

	private final NamedParameterJdbcTemplate jdbc;

	NewsSearch(NamedParameterJdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	enum Sort {

		LATEST, VIEWS

	}

	/** limit 행 (다음 페이지 판단은 호출하는 쪽이 한 건 더 읽어서 한다). team·q는 null이면 조건 없음 */
	List<Row> find(Integer team, Sort sort, String q, int limit, long offset) {
		List<String> where = new ArrayList<>();
		MapSqlParameterSource params = new MapSqlParameterSource().addValue("limit", limit).addValue("offset", offset);
		if (team != null) {
			where.add("team_ids @> ARRAY[CAST(:team AS integer)]");
			params.addValue("team", team);
		}
		if (sort == Sort.VIEWS) {
			where.add("published_at >= now() - interval '" + VIEWS_WINDOW + "'");
		}
		if (q != null) {
			where.add("(title ILIKE :q ESCAPE '\\' OR title_ko ILIKE :q ESCAPE '\\' OR summary_ko ILIKE :q ESCAPE '\\')");
			params.addValue("q", "%" + escapeLike(q) + "%");
		}
		StringBuilder sql = new StringBuilder("SELECT ").append(COLUMNS).append(" FROM news_articles");
		if (!where.isEmpty()) {
			sql.append(" WHERE ").append(String.join(" AND ", where));
		}
		sql.append((sort == Sort.VIEWS) ? " ORDER BY click_count DESC, published_at DESC, article_id"
				: " ORDER BY published_at DESC, article_id");
		sql.append(" LIMIT :limit OFFSET :offset");
		return jdbc.query(sql.toString(), params, ROW);
	}

	/** LIKE 패턴에서 \ % _를 글자 그대로 (ESCAPE '\') */
	static String escapeLike(String text) {
		return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_");
	}

	private static Row row(ResultSet rs, int rowNum) throws SQLException {
		Array teams = rs.getArray("team_ids");
		List<Integer> teamIds = (teams != null) ? Arrays.asList((Integer[]) teams.getArray()) : List.of();
		return new Row(rs.getString("article_id").trim(), rs.getString("source"), teamIds, rs.getString("title"),
				rs.getString("title_ko"), rs.getString("summary_ko"), rs.getString("url"), rs.getString("thumbnail_url"),
				rs.getInt("click_count"), rs.getObject("published_at", OffsetDateTime.class).toInstant());
	}

	record Row(String id, String source, List<Integer> teamIds, String title, String titleKo, String summaryKo,
			String url, String thumbnailUrl, int clickCount, Instant publishedAt) {

	}

}
