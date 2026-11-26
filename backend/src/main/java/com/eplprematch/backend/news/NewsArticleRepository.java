package com.eplprematch.backend.news;

import org.springframework.data.jpa.repository.JpaRepository;

/** news_articles 엔티티 저장소. 목록 쿼리는 조건을 조합하는 NewsSearch로 옮겼다 */
public interface NewsArticleRepository extends JpaRepository<NewsArticle, String> {

}
