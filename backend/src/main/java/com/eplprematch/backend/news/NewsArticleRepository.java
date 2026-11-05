package com.eplprematch.backend.news;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface NewsArticleRepository extends JpaRepository<NewsArticle, String> {

	// 발행 시각이 같으면 article_id로 순서를 고정해 페이지 사이에 기사가 겹치거나 빠지지 않게 한다
	@Query(value = "SELECT * FROM news_articles ORDER BY published_at DESC, article_id LIMIT :limit OFFSET :offset",
			nativeQuery = true)
	List<NewsArticle> findPage(int limit, long offset);

	// team_ids의 GIN 인덱스를 타도록 = ANY 대신 @> (포함) 연산자를 쓴다
	@Query(value = """
			SELECT * FROM news_articles WHERE team_ids @> ARRAY[CAST(:team AS integer)]
			ORDER BY published_at DESC, article_id LIMIT :limit OFFSET :offset
			""", nativeQuery = true)
	List<NewsArticle> findPageByTeam(int team, int limit, long offset);

}
