-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V8부터 새 파일로
-- 기준: 3단계 리뷰 반영 ② (load-to-rds 실행 결과 기록, 오래된 원본이 새 데이터를 덮지 않게)

-- collection_runs: 데이터는 넣었지만 수집 실패·건너뛴 행·경고가 있는 실행을 partial로 남긴다.
-- details는 적재 결과 요약 {key, skippedBy, warnings, collectorRun}. 예전 행은 NULL로 둔다.
-- 제약 이름은 V1 인라인 CHECK의 자동 이름이다. 이름이 다르면 IF EXISTS로 조용히 넘기지 않고 여기서 실패하게 둔다
ALTER TABLE collection_runs DROP CONSTRAINT collection_runs_status_check;
ALTER TABLE collection_runs ADD CONSTRAINT collection_runs_status_check
    CHECK (status IN ('running', 'success', 'partial', 'failed'));
ALTER TABLE collection_runs ADD COLUMN details jsonb;

-- lineups.fetched_at: 공식·실제 선발 원본을 받은 시각(API-Football 묶음의 경기별 fetchedAt, 없으면 저장 시각).
-- 적재는 이 값이 더 새롭거나 같을 때만 덮는다. 기존 행은 NULL = 시각 모름 → 다음 적재가 항상 덮는다(지금 동작과 같음).
-- created_at으로 채우지 않는다: 적재 시각은 받은 시각보다 늦어 정상 원본을 막을 수 있다
ALTER TABLE lineups ADD COLUMN fetched_at timestamptz;
