package com.eplprematch.backend.news;

import java.time.Instant;
import java.util.List;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "news_articles")
public class NewsArticle {

	@Id
	@JdbcTypeCode(SqlTypes.CHAR)
	@Column(name = "article_id", length = 64)
	private String articleId;

	@Column(nullable = false, length = 20)
	private String source;

	@JdbcTypeCode(SqlTypes.ARRAY)
	@Column(name = "team_ids", nullable = false)
	private List<Integer> teamIds;

	@Column(nullable = false)
	private String title;

	@Column(name = "title_ko")
	private String titleKo;

	@Column(name = "summary_ko")
	private String summaryKo;

	@Column(nullable = false)
	private String url;

	@Column(name = "published_at", nullable = false)
	private Instant publishedAt;

	/** V10: RSS 사진 주소 (https·매체별 허용 호스트, 적재가 검사). 없으면 null */
	@Column(name = "thumbnail_url")
	private String thumbnailUrl;

	protected NewsArticle() {
	}

	public String getArticleId() {
		return articleId;
	}

	public String getSource() {
		return source;
	}

	public List<Integer> getTeamIds() {
		return teamIds;
	}

	public String getTitle() {
		return title;
	}

	public String getTitleKo() {
		return titleKo;
	}

	public String getSummaryKo() {
		return summaryKo;
	}

	public String getUrl() {
		return url;
	}

	public Instant getPublishedAt() {
		return publishedAt;
	}

	public String getThumbnailUrl() {
		return thumbnailUrl;
	}

}
