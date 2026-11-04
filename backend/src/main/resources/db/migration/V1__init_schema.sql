-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V3부터 새 파일로
-- 기준: docs/PLAN.md 10-1절 (MVP 12개 테이블)

CREATE TABLE teams (
    team_id        integer      PRIMARY KEY,
    name           varchar(100) NOT NULL,
    short_name     varchar(50),
    tla            char(3),
    name_ko        varchar(50)  NOT NULL,
    crest_url      text,
    fpl_code       integer      UNIQUE,
    fpl_id         smallint     UNIQUE,
    clubelo_name   varchar(50)  UNIQUE,
    apifootball_id integer      UNIQUE,
    aliases        text[]       DEFAULT '{}',
    active         boolean      NOT NULL DEFAULT true,
    updated_at     timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE players (
    player_id               integer      PRIMARY KEY,
    fpl_code                integer      UNIQUE,
    team_id                 integer      NOT NULL REFERENCES teams (team_id),
    web_name                varchar(50)  NOT NULL,
    first_name              varchar(50),
    second_name             varchar(50),
    position                varchar(3)   CHECK (position IN ('GKP', 'DEF', 'MID', 'FWD')),
    status                  char(1)      CHECK (status IN ('a', 'd', 'i', 's', 'u', 'n')),
    news                    text,
    news_added_at           timestamptz,
    chance_of_playing_next  smallint     CHECK (chance_of_playing_next IN (0, 25, 50, 75, 100)),
    minutes                 integer      NOT NULL DEFAULT 0,
    starts                  smallint     NOT NULL DEFAULT 0,
    goals                   smallint     NOT NULL DEFAULT 0,
    assists                 smallint     NOT NULL DEFAULT 0,
    clean_sheets            smallint     NOT NULL DEFAULT 0,
    yellow_cards            smallint     NOT NULL DEFAULT 0,
    red_cards               smallint     NOT NULL DEFAULT 0,
    saves                   smallint     NOT NULL DEFAULT 0,
    xg                      numeric(5,2),
    xa                      numeric(5,2),
    aliases                 text[]       DEFAULT '{}',
    updated_at              timestamptz  NOT NULL DEFAULT now()
);

CREATE INDEX idx_players_team_id ON players (team_id);

CREATE TABLE matches (
    match_id               integer     PRIMARY KEY,
    season                 smallint    NOT NULL,
    matchday               smallint    NOT NULL,
    kickoff_at             timestamptz NOT NULL,
    home_team_id           integer     NOT NULL REFERENCES teams (team_id),
    away_team_id           integer     NOT NULL REFERENCES teams (team_id),
    status                 varchar(20) NOT NULL,
    home_score             smallint,
    away_score             smallint,
    fpl_fixture_id         integer     UNIQUE,
    apifootball_fixture_id integer     UNIQUE,
    updated_at             timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_matches_season_matchday ON matches (season, matchday);
CREATE INDEX idx_matches_kickoff_at ON matches (kickoff_at);
CREATE INDEX idx_matches_home_team_id ON matches (home_team_id);
CREATE INDEX idx_matches_away_team_id ON matches (away_team_id);

CREATE TABLE standings (
    season         smallint    NOT NULL,
    team_id        integer     NOT NULL REFERENCES teams (team_id),
    position       smallint    NOT NULL,
    played         smallint    NOT NULL,
    won            smallint    NOT NULL,
    draw           smallint    NOT NULL,
    lost           smallint    NOT NULL,
    goals_for      smallint    NOT NULL,
    goals_against  smallint    NOT NULL,
    goal_diff      smallint    NOT NULL,
    points         smallint    NOT NULL,
    form           varchar(20),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (season, team_id)
);

CREATE TABLE team_elo (
    team_id      integer      NOT NULL REFERENCES teams (team_id),
    rating_date  date         NOT NULL,
    elo          numeric(7,2) NOT NULL,
    PRIMARY KEY (team_id, rating_date)
);

CREATE TABLE player_match_stats (
    player_id     integer      NOT NULL REFERENCES players (player_id),
    match_id      integer      NOT NULL REFERENCES matches (match_id),
    team_id       integer      NOT NULL REFERENCES teams (team_id),
    started       boolean      NOT NULL,
    minutes       smallint     NOT NULL DEFAULT 0,
    goals         smallint     NOT NULL DEFAULT 0,
    assists       smallint     NOT NULL DEFAULT 0,
    yellow_cards  smallint     NOT NULL DEFAULT 0,
    red_cards     smallint     NOT NULL DEFAULT 0,
    saves         smallint     NOT NULL DEFAULT 0,
    bps           smallint,
    xg            numeric(4,2),
    xa            numeric(4,2),
    PRIMARY KEY (player_id, match_id)
);

CREATE INDEX idx_player_match_stats_match_id ON player_match_stats (match_id);
CREATE INDEX idx_player_match_stats_team_match ON player_match_stats (team_id, match_id);

CREATE TABLE lineups (
    match_id    integer     NOT NULL REFERENCES matches (match_id),
    team_id     integer     NOT NULL REFERENCES teams (team_id),
    kind        varchar(10) NOT NULL CHECK (kind IN ('predicted', 'official', 'actual')),
    formation   varchar(10),
    players     jsonb       NOT NULL,
    method      varchar(20) NOT NULL,
    hit_count   smallint,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (match_id, team_id, kind)
);

CREATE TABLE predictions (
    match_id       integer      NOT NULL REFERENCES matches (match_id),
    model_version  varchar(40)  NOT NULL,
    p_home         numeric(5,4) NOT NULL CHECK (p_home BETWEEN 0 AND 1),
    p_draw         numeric(5,4) NOT NULL CHECK (p_draw BETWEEN 0 AND 1),
    p_away         numeric(5,4) NOT NULL CHECK (p_away BETWEEN 0 AND 1),
    predicted_at   timestamptz  NOT NULL,
    features       jsonb,
    PRIMARY KEY (match_id, model_version),
    CONSTRAINT predictions_sum_check CHECK (p_home + p_draw + p_away BETWEEN 0.999 AND 1.001)
);

CREATE TABLE vote_counts (
    match_id    integer     PRIMARY KEY REFERENCES matches (match_id),
    home        integer     NOT NULL DEFAULT 0 CHECK (home >= 0),
    draw        integer     NOT NULL DEFAULT 0 CHECK (draw >= 0),
    away        integer     NOT NULL DEFAULT 0 CHECK (away >= 0),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE match_stats (
    match_id    integer     PRIMARY KEY REFERENCES matches (match_id),
    home_stats  jsonb       NOT NULL,
    away_stats  jsonb       NOT NULL,
    fetched_at  timestamptz NOT NULL
);

CREATE TABLE collection_runs (
    run_id       bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source       varchar(30) NOT NULL,
    started_at   timestamptz NOT NULL,
    finished_at  timestamptz,
    status       varchar(10) CHECK (status IN ('running', 'success', 'failed')),
    item_count   integer,
    error        text
);

CREATE INDEX idx_collection_runs_source_finished ON collection_runs (source, finished_at DESC);

CREATE TABLE news_articles (
    article_id    char(64)    PRIMARY KEY,
    source        varchar(20) CHECK (source IN ('bbc', 'sky', 'athletic')),
    team_ids      integer[]   NOT NULL DEFAULT '{}',
    title         text        NOT NULL,
    title_ko      text,
    summary_src   text,
    summary_ko    text,
    url           text        NOT NULL UNIQUE,
    published_at  timestamptz NOT NULL,
    collected_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_news_articles_published_at ON news_articles (published_at DESC);
CREATE INDEX idx_news_articles_team_ids ON news_articles USING GIN (team_ids);
