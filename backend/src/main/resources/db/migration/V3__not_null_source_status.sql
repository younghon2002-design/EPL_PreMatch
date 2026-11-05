-- news_articles.source와 collection_runs.status에 NOT NULL을 더한다.
-- 이유: API가 이 값으로 출처를 표시하고(뉴스) 마지막 성공 시각을 집계한다(/api/meta/freshness).
--       V1에는 CHECK만 있어 null이 들어갈 수 있었고, null 행은 화면에서 출처 없음·집계 누락이 된다.
-- 기존 null 행을 기본값으로 채우지 않는다. null 행이 있으면 이 마이그레이션이 실패하므로,
-- 그 행을 수집 코드 쪽에서 확인해 고친 뒤 다시 적용한다(잘못된 값을 조용히 만들지 않기 위해).

ALTER TABLE news_articles ALTER COLUMN source SET NOT NULL;

ALTER TABLE collection_runs ALTER COLUMN status SET NOT NULL;
