package com.eplprematch.backend.news;

import java.sql.Array;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.Arrays;
import java.util.List;

import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * /api/news 목록 쿼리. 조건을 조합하므로 JPA 고정 쿼리 대신 SQL을 만든다(값은 모두 바인딩 변수).
 * 발행 시각 최신순, 같으면 article_id로 순서를 고정해 페이지 사이에 기사가 겹치거나 빠지지 않게 한다.
 * 팀 조건은 team_ids의 GIN 인덱스를 타도록 = ANY 대신 @> (포함) 연산자를 쓴다.
 */
@Component
class NewsSearch {

	private static final String COLUMNS = "article_id, source, team_ids, title, title_ko, summary_ko, url, thumbnail_url, "
			+ "published_at";

	private static final RowMapper<Row> ROW = NewsSearch::row;

	private final NamedParameterJdbcTemplate jdbc;

	NewsSearch(NamedParameterJdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** limit 행 (다음 페이지 판단은 호출하는 쪽이 한 건 더 읽어서 한다) */
	List<Row> find(Integer team, int limit, long offset) {
		StringBuilder sql = new StringBuilder("SELECT ").append(COLUMNS).append(" FROM news_articles");
		MapSqlParameterSource params = new MapSqlParameterSource().addValue("limit", limit).addValue("offset", offset);
		if (team != null) {
			sql.append(" WHERE team_ids @> ARRAY[CAST(:team AS integer)]");
			params.addValue("team", team);
		}
		sql.append(" ORDER BY published_at DESC, article_id LIMIT :limit OFFSET :offset");
		return jdbc.query(sql.toString(), params, ROW);
	}

	private static Row row(ResultSet rs, int rowNum) throws SQLException {
		Array teams = rs.getArray("team_ids");
		List<Integer> teamIds = (teams != null) ? Arrays.asList((Integer[]) teams.getArray()) : List.of();
		return new Row(rs.getString("article_id").trim(), rs.getString("source"), teamIds, rs.getString("title"),
				rs.getString("title_ko"), rs.getString("summary_ko"), rs.getString("url"), rs.getString("thumbnail_url"),
				rs.getObject("published_at", OffsetDateTime.class).toInstant());
	}

	record Row(String id, String source, List<Integer> teamIds, String title, String titleKo, String summaryKo,
			String url, String thumbnailUrl, Instant publishedAt) {

	}

}
