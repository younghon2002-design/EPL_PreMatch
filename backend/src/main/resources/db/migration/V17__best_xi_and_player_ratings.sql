-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- 기준: docs/intent/stage-best-xi-ratings.md (12-5)
-- 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py).
--
-- 베스트 11: FPL 라운드(event)가 finished·data_checked일 때 FPL 공식 라운드 베스트 11을 한 번 넣고 고치지 않는다.
-- 적재는 INSERT ... ON CONFLICT DO NOTHING만 쓰고, epl_loader에서 두 표의 UPDATE를 뺀다(infra/sql/loader-role.sql).
-- position·team_id·points는 선정 당시 값(스냅숏), 이름은 players에서 읽는다.
-- fpl_code는 선정 당시 FPL code(players.fpl_code와 같은 값). player_id는 시즌마다 바뀌는 FPL id라 다음 시즌 전환 때
-- 이 값으로 기록을 잇는다. 그때 player_id가 다른 사람에게 다시 쓰여도 막히지 않게 fpl_code에는 FK를 걸지 않는다.
--
-- 선수 평점: API-Football /fixtures?id= 원본(api-football-fixtures)의 players[].statistics[0].games.rating.
-- 뛴 선수(minutes >= 1)만 넣는다. 선수 짝은 저장하지 않고 읽을 때 players.apifootball_id(사진과 같은 키)로 잇는다.
-- 같은 경기의 더 새 원본(fetched_at)이 오면 덮는다. epl_loader에 DELETE가 없어 새 원본에서 빠진 선수 행이 남으므로
-- 읽는 쪽은 경기·팀마다 가장 새 원본의 행만 보이는 뷰 current_match_player_ratings를 쓴다.

CREATE TABLE best_xi_rounds (
    season              smallint    NOT NULL,
    round               smallint    NOT NULL CHECK (round BETWEEN 1 AND 38),
    top_player_id       integer     NOT NULL REFERENCES players (player_id),
    top_player_fpl_code integer     NOT NULL,
    top_points          smallint    NOT NULL,
    deadline_at         timestamptz NOT NULL,
    fetched_at          timestamptz NOT NULL,
    source_key          text        NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (season, round)
);

CREATE TABLE best_xi_players (
    season    smallint   NOT NULL,
    round     smallint   NOT NULL,
    slot      smallint   NOT NULL CHECK (slot BETWEEN 1 AND 11),
    player_id integer    NOT NULL REFERENCES players (player_id),
    fpl_code  integer    NOT NULL,
    position  varchar(3) NOT NULL CHECK (position IN ('GKP', 'DEF', 'MID', 'FWD')),
    team_id   integer    NOT NULL REFERENCES teams (team_id),
    points    smallint   NOT NULL,
    PRIMARY KEY (season, round, slot),
    UNIQUE (season, round, player_id),
    FOREIGN KEY (season, round) REFERENCES best_xi_rounds (season, round)
);

CREATE INDEX idx_best_xi_players_season_player ON best_xi_players (season, player_id);

CREATE TABLE match_player_ratings (
    match_id              integer      NOT NULL REFERENCES matches (match_id),
    apifootball_player_id integer      NOT NULL,
    team_id               integer      NOT NULL REFERENCES teams (team_id),
    apifootball_name      varchar(100) NOT NULL,
    minutes               smallint     NOT NULL CHECK (minutes > 0),
    rating                numeric(4,2) CHECK (rating > 0 AND rating <= 10),
    fetched_at            timestamptz  NOT NULL,
    PRIMARY KEY (match_id, apifootball_player_id)
);

CREATE INDEX idx_match_player_ratings_player ON match_player_ratings (apifootball_player_id);

CREATE VIEW current_match_player_ratings AS
SELECT r.*
FROM match_player_ratings r
WHERE r.fetched_at = (SELECT max(x.fetched_at) FROM match_player_ratings x
                      WHERE x.match_id = r.match_id AND x.team_id = r.team_id);
