-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- 기준: docs/intent/stage-player-info.md (12-1 결정 ①~⑩)와 그 계획
-- 선수 정보(나이·국적·등번호·한글 이름)와 출처 짝 ID. 모두 NULL 허용이고, 못 찾은 선수는 NULL로 남는다.
-- 생년월일은 출처마다 따로 둔다(FPL·football-data·위키데이터). 어느 값을 보일지는 backend PlayerInfo가 한 곳에서 고른다
-- (적재끼리 같은 칸을 번갈아 덮지 않고, 규칙을 바꿔도 다시 적재할 필요가 없게).
-- 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py의 분할기).
--
-- fpl_birth_date·team_join_date: FPL bootstrap 원문 (load_to_rds fpl). team_join_date는 위키백과 이적 '성만' 짝의 근거
-- known_name: FPL이 화면에 쓰는 이름(예: 'Gabriel Magalhães', 'António Silva'). 다른 출처 이름 매칭에서 정확 일치 후보로 쓴다
-- footballdata_id·fd_birth_date·nationality: football-data 팀 명단(/competitions/PL/teams)과 짝지은 값. nationality는 영어 원문
-- nationality_ko·name_ko: lambdas/common/names_ko.json 사전 (키 players.fpl_code). 사전에 없으면 NULL
-- shirt_number: API-Football 팀 명단(/players/squads)의 등번호. 지금 소속 팀 명단에 있을 때만
-- apifootball_match: 팀 명단으로 찾은 사진 짝의 단계. NULL이면 라인업에서 찾은 strong 짝이거나 V14 전 짝
-- wikidata_id·wikidata_birth_date: 위키데이터 사람(이름 + 생년월일이 맞을 때만 짝). 생년월일은 일 정밀도이고 값이 하나일 때만

ALTER TABLE players
    ADD COLUMN fpl_birth_date date,
    ADD COLUMN team_join_date date,
    ADD COLUMN known_name varchar(100),
    ADD COLUMN footballdata_id integer UNIQUE,
    ADD COLUMN fd_birth_date date,
    ADD COLUMN nationality varchar(50),
    ADD COLUMN nationality_ko varchar(30),
    ADD COLUMN shirt_number smallint CHECK (shirt_number BETWEEN 1 AND 99),
    ADD COLUMN name_ko varchar(50),
    ADD COLUMN apifootball_match varchar(12) CHECK (apifootball_match IN ('squad-strong', 'squad-weak')),
    ADD COLUMN wikidata_id varchar(16) UNIQUE CHECK (wikidata_id ~ '^Q[1-9][0-9]*$'),
    ADD COLUMN wikidata_birth_date date;
