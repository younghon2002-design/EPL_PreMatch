-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V11부터 새 파일로 (V11은 C2 예측 게임 예정)
-- 기준: 7-1 뉴스에 더한 두 가지 (11-26 영훈 결정·11-27 팀원 요청). 뉴스 열 두 개만 더한다

-- 1. 썸네일: RSS의 사진 주소 하나 (수집 collect_news/rss.py가 고르고 load_to_rds/news.py가 다시 검사한다). 사진은 받지 않는다.
-- NULL이면 사진 없음. 이 CHECK는 안전망일 뿐이고, 실제 상한(500자)과 매체별 허용 호스트는 코드에서 관리한다
-- (피드 확인 뒤 코드 상한만 바꿀 수 있게. 적용된 마이그레이션은 고칠 수 없다)
ALTER TABLE news_articles ADD COLUMN thumbnail_url text
    CONSTRAINT news_articles_thumbnail_url_check
        CHECK (thumbnail_url IS NULL OR (thumbnail_url LIKE 'https://%' AND length(thumbnail_url) <= 2048));

-- 2. 조회 수: POST /api/news/{id}/click이 한 문장(click_count = click_count + 1)으로만 늘린다. 적재 UPSERT는 건드리지 않는다.
-- 누가 눌렀는지·IP는 남기지 않는다
ALTER TABLE news_articles ADD COLUMN click_count integer NOT NULL DEFAULT 0
    CONSTRAINT news_articles_click_count_check CHECK (click_count >= 0);
