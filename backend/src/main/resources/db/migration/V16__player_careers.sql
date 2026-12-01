-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- 기준: docs/intent/stage-player-info.md 결정 ⑩(위키데이터 경력)과 그 계획(2차 수정: 한국어 라벨)
-- 위키데이터 사람(P54 소속 팀 문장)과 짝지은 FPL 선수의 소속 이력. 문장 id(statement_id)는 위키데이터가 바꾸지 않는 키다.
-- 국가대표 문장은 넣지 않는다. 날짜는 위키데이터 정밀도(9 연, 10 월, 11 일)와 함께 그대로 두고 응답은 연도만 쓴다.
-- team_id는 우리 20팀이면 채우고, 다른 리그 구단은 이름(영어 라벨 team_name, 한국어 라벨 team_name_ko)만 있다.
-- epl_loader에 DELETE가 없어(infra/sql/loader-role.sql) 원본에서 사라진 문장은 removed_at을 찍는다.
-- players.wikidata_label_ko: 짝지은 사람의 한국어 라벨. 한글 이름 사전(name_ko) 검수 대조용이고 응답에는 내보내지 않는다.
-- 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py).

ALTER TABLE players ADD COLUMN wikidata_label_ko varchar(100);

CREATE TABLE player_careers (
    player_id integer NOT NULL REFERENCES players (player_id),
    statement_id varchar(100) NOT NULL,
    team_qid varchar(16) NOT NULL CHECK (team_qid ~ '^Q[1-9][0-9]*$'),
    team_name varchar(100) NOT NULL,
    team_name_ko varchar(100),
    team_id integer REFERENCES teams (team_id),
    starts_on date,
    starts_precision smallint CHECK (starts_precision IN (9, 10, 11)),
    ends_on date,
    ends_precision smallint CHECK (ends_precision IN (9, 10, 11)),
    is_loan boolean NOT NULL DEFAULT false,
    is_youth boolean NOT NULL DEFAULT false,
    fetched_at timestamptz NOT NULL,
    removed_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, statement_id),
    CHECK ((starts_on IS NULL) = (starts_precision IS NULL)),
    CHECK ((ends_on IS NULL) = (ends_precision IS NULL)),
    CHECK (ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on)
);
