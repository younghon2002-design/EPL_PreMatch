-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- 기준: docs/intent/stage-player-info.md 결정 ④⑤⑥(위키백과 이적 표, 2025 여름 · 2025–26 겨울 · 2026 여름)과 그 계획
-- 위키백과 'List of English football transfers <창>' 페이지의 이적 표(Transfers)·임대 표(Loans) 행 중 우리 20팀이 낀 행만 둔다.
-- window_code는 창이 열리는 연-월(2025-06 여름, 2026-01 겨울 …)이라 글자 순서가 시간 순서다.
-- row_key는 같은 창 안에서 행을 가리키는 자연 키(종류|날짜|정규화한 선수 이름|보낸 팀|받은 팀|같은 내용의 순번)다.
-- epl_loader에는 DELETE가 없어(infra/sql/loader-role.sql) 원본에서 사라진 행은 지우지 않고 removed_at을 찍는다.
-- fetched_at은 그 행을 쓴 원본의 받은 시각이고, 적재는 저장된 것보다 오래된 원본을 그 창 단위로 건너뛴다.
-- 이적료 fee_text는 각주를 뺀 원문(£52m, Undisclosed, Free)이고 fee_type은 그 종류다. 임대는 이적료 칸이 없어 둘 다 NULL.
-- player_id는 FPL 선수와 이름으로 짝지은 결과(못 찾으면 NULL, 행은 남는다). 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py).

CREATE TABLE transfers (
    transfer_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    window_code char(7) NOT NULL CHECK (window_code ~ '^20[0-9]{2}-(01|06)$'),
    row_key text NOT NULL,
    kind varchar(8) NOT NULL CHECK (kind IN ('transfer', 'loan')),
    transfer_date date NOT NULL,
    loan_end_date date,
    player_name varchar(100) NOT NULL,
    player_id integer REFERENCES players (player_id),
    player_match varchar(10) CHECK (player_match IN ('exact', 'accent', 'surname')),
    from_team_id integer REFERENCES teams (team_id),
    from_name varchar(100) NOT NULL,
    to_team_id integer REFERENCES teams (team_id),
    to_name varchar(100) NOT NULL,
    fee_text varchar(100),
    fee_type varchar(12) CHECK (fee_type IN ('amount', 'undisclosed', 'free', 'unknown')),
    source_url text NOT NULL,
    fetched_at timestamptz NOT NULL,
    removed_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (window_code, row_key),
    CHECK ((player_id IS NULL) = (player_match IS NULL)),
    CHECK ((kind = 'loan') = (fee_type IS NULL)),
    CHECK (kind = 'loan' OR loan_end_date IS NULL),
    CHECK (from_team_id IS NOT NULL OR to_team_id IS NOT NULL)
);

CREATE INDEX idx_transfers_player ON transfers (player_id) WHERE player_id IS NOT NULL;
CREATE INDEX idx_transfers_to_team ON transfers (to_team_id, window_code);
CREATE INDEX idx_transfers_from_team ON transfers (from_team_id, window_code);
