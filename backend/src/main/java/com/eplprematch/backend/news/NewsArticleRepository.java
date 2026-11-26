package com.eplprematch.backend.news;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.transaction.annotation.Transactional;

/** news_articles 엔티티 저장소. 목록 쿼리는 조건을 조합하는 NewsSearch로 옮겼다 */
public interface NewsArticleRepository extends JpaRepository<NewsArticle, String> {

	/** 조회 수 +1 (V10). 읽고 쓰지 않고 한 문장이라 동시에 눌러도 빠지지 않는다. 바뀐 행 수(없는 기사면 0) */
	@Modifying
	@Transactional
	@Query(value = "UPDATE news_articles SET click_count = click_count + 1 WHERE article_id = :id", nativeQuery = true)
	int addClick(String id);

}
