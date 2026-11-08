-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V7부터 새 파일로
-- 기준: docs/PLAN.md 6-1절·9절 (API-Football 공식·실제 선발을 FPL 선수와 매핑, 이름·팀·포지션으로)
-- 한 번 찾은 API-Football 선수 ID를 저장해 다음 적재(3-3b 공식 선발 포함)부터 바로 쓴다. 못 찾은 선수는 NULL

ALTER TABLE players ADD COLUMN apifootball_id integer UNIQUE;
