-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V5부터 새 파일로
-- 기준: docs/PLAN.md 10절 (3단계 V4: 이번 시즌 경기별 xG 숫자와 출처, 경기별 자책골)
-- xG 값은 3-2(football-data.co.uk)·3-3(API-Football) 수집에서 채운다. 그 전까지는 NULL

ALTER TABLE matches
    ADD COLUMN home_xg   numeric(4,2),
    ADD COLUMN away_xg   numeric(4,2),
    ADD COLUMN xg_source varchar(30);

ALTER TABLE player_match_stats
    ADD COLUMN own_goals smallint NOT NULL DEFAULT 0;
