-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V12부터 새 파일로
-- C2 예측 게임 서버 (docs/intent/stage-c2-game-server.md): 닉네임 프로필, 세션, 포인트 거래 내역, 예측, 시즌 예측, 보유 아이템.
-- 가상 포인트만 다룬다(충전·환전·선물·현금화 없음). 개인정보는 닉네임·동의 여부·응원 팀·알림 설정만 저장하고
-- IP·토큰 원문·복구 코드 원문은 어디에도 저장하지 않는다(토큰·복구 코드는 SHA-256만).
-- 웹 서버(Spring, JdbcTemplate)만 쓴다. 적재 Lambda(epl_loader)에는 권한을 주지 않는다(infra/sql/loader-role.sql).
-- 이 파일은 lambdas/tests/conftest.py의 SQL 분할기도 읽으므로 일반 DDL과 -- 주석만 쓴다.

-- 1. 프로필. balance는 잔액 캐시(거래 내역 delta 합과 같다), profit은 정산된 예측의 순이익 캐시(랭킹).
-- 포인트를 바꾸는 요청은 모두 이 행을 먼저 잠근다(같은 사람의 요청은 한 줄로 선다)
CREATE TABLE game_profiles (
    profile_id     bigserial    PRIMARY KEY,
    nickname       varchar(12)  NOT NULL,
    nickname_key   text         NOT NULL,
    team_id        integer      REFERENCES teams (team_id),
    agree_age      boolean      NOT NULL,
    agree_terms    boolean      NOT NULL,
    agree_alerts   boolean      NOT NULL,
    alerts         jsonb,
    recovery_hash  bytea        NOT NULL,
    balance        integer      NOT NULL,
    profit         integer      NOT NULL DEFAULT 0,
    first_pick_at  timestamptz,
    load_test      boolean      NOT NULL DEFAULT false,
    created_at     timestamptz  NOT NULL,
    CONSTRAINT game_profiles_nickname_key_unique UNIQUE (nickname_key),
    CONSTRAINT game_profiles_recovery_hash_unique UNIQUE (recovery_hash),
    CONSTRAINT game_profiles_balance_check CHECK (balance >= 0),
    CONSTRAINT game_profiles_recovery_hash_check CHECK (octet_length(recovery_hash) = 32)
);

-- 랭킹: 예측을 한 번이라도 저장한 프로필(first_pick_at), 부하 테스트(k6) 프로필 제외
CREATE INDEX game_profiles_rank_idx ON game_profiles (profit DESC) WHERE first_pick_at IS NOT NULL AND NOT load_test;

-- 2. 세션: 기기(브라우저)마다 한 행. 쿠키 epl_game의 토큰은 SHA-256만 저장한다
CREATE TABLE game_sessions (
    token_hash    bytea        PRIMARY KEY,
    profile_id    bigint       NOT NULL REFERENCES game_profiles (profile_id) ON DELETE CASCADE,
    created_at    timestamptz  NOT NULL,
    last_seen_at  timestamptz  NOT NULL,
    expires_at    timestamptz  NOT NULL,
    CONSTRAINT game_sessions_token_hash_check CHECK (octet_length(token_hash) = 32)
);

CREATE INDEX game_sessions_profile_idx ON game_sessions (profile_id);

-- 3. 거래 내역: 포인트가 바뀔 때마다 한 줄(바뀌지 않는 빗나감도 delta 0으로 한 줄). 지우거나 고치지 않는다.
-- ref_key는 한 번만 받는 것의 열쇠(join, checkin:<KST 날짜>, refill:<KST 월요일>, settle:<pick_id>, void:<pick_id>).
-- 같은 프로필에 같은 ref_key는 두 번 들어갈 수 없다(NULL은 여러 번 가능: 예측·반환·구매)
CREATE TABLE game_ledger (
    entry_id       bigserial    PRIMARY KEY,
    profile_id     bigint       NOT NULL REFERENCES game_profiles (profile_id) ON DELETE CASCADE,
    created_at     timestamptz  NOT NULL,
    type           varchar(10)  NOT NULL,
    text           varchar(200) NOT NULL,
    delta          integer      NOT NULL,
    balance_after  integer      NOT NULL,
    ref_key        varchar(40),
    CONSTRAINT game_ledger_ref_key_unique UNIQUE (profile_id, ref_key),
    CONSTRAINT game_ledger_type_check
        CHECK (type IN ('join', 'checkin', 'pick', 'refund', 'win', 'miss', 'shop', 'refill')),
    CONSTRAINT game_ledger_balance_after_check CHECK (balance_after >= 0)
);

CREATE INDEX game_ledger_history_idx ON game_ledger (profile_id, entry_id DESC);

-- 4. 경기 예측: 프로필·경기마다 한 행. 바꾸면 이 행을 고친다(이력은 거래 내역에 남는다).
-- multiplier는 저장한 순간의 보상 배수로 고정된다. 연기·취소된 경기의 대기 예측은 참여 포인트를 돌려주고 행을 지운다
CREATE TABLE game_picks (
    pick_id     bigserial     PRIMARY KEY,
    profile_id  bigint        NOT NULL REFERENCES game_profiles (profile_id) ON DELETE CASCADE,
    match_id    integer       NOT NULL REFERENCES matches (match_id),
    choice      varchar(4)    NOT NULL,
    stake       integer       NOT NULL,
    multiplier  numeric(6, 2) NOT NULL,
    status      varchar(7)    NOT NULL DEFAULT 'pending',
    payout      integer,
    picked_at   timestamptz   NOT NULL,
    settled_at  timestamptz,
    CONSTRAINT game_picks_one_per_match UNIQUE (profile_id, match_id),
    CONSTRAINT game_picks_choice_check CHECK (choice IN ('HOME', 'DRAW', 'AWAY')),
    CONSTRAINT game_picks_stake_check CHECK (stake IN (50, 100, 300, 500)),
    CONSTRAINT game_picks_multiplier_check CHECK (multiplier > 0),
    CONSTRAINT game_picks_status_check CHECK (status IN ('pending', 'won', 'lost')),
    CONSTRAINT game_picks_settled_check
        CHECK ((status = 'pending' AND payout IS NULL AND settled_at IS NULL)
            OR (status <> 'pending' AND payout >= 0 AND settled_at IS NOT NULL))
);

-- 정산 대상 찾기: 대기 중인 예측만
CREATE INDEX game_picks_pending_idx ON game_picks (match_id) WHERE status = 'pending';
CREATE INDEX game_picks_profile_idx ON game_picks (profile_id);

-- 5. 시즌 특별 예측(우승팀): 프로필·시즌마다 한 행. team_id 0은 '그 외 팀'(팀이 아니라 FK 없음).
-- 이번 범위는 저장만(정산은 시즌 종료 뒤)
CREATE TABLE game_season_picks (
    profile_id  bigint        NOT NULL REFERENCES game_profiles (profile_id) ON DELETE CASCADE,
    season      smallint      NOT NULL,
    team_id     integer       NOT NULL,
    name        varchar(50)   NOT NULL,
    stake       integer       NOT NULL,
    multiplier  numeric(8, 2) NOT NULL,
    status      varchar(7)    NOT NULL DEFAULT 'pending',
    picked_at   timestamptz   NOT NULL,
    PRIMARY KEY (profile_id, season),
    CONSTRAINT game_season_picks_team_check CHECK (team_id >= 0),
    CONSTRAINT game_season_picks_stake_check CHECK (stake IN (100, 300, 500, 1000)),
    CONSTRAINT game_season_picks_multiplier_check CHECK (multiplier > 0),
    CONSTRAINT game_season_picks_status_check CHECK (status IN ('pending', 'won', 'lost'))
);

-- 6. 보유한 꾸미기 아이템. 아이템 목록은 코드(game/ShopCatalog, frontend/src/api/local/shopItems.js와 같음).
-- 장착은 보유한 것만, 분류마다 하나
CREATE TABLE game_owned_items (
    profile_id   bigint       NOT NULL REFERENCES game_profiles (profile_id) ON DELETE CASCADE,
    item_id      varchar(20)  NOT NULL,
    category     varchar(8)   NOT NULL,
    equipped     boolean      NOT NULL DEFAULT false,
    acquired_at  timestamptz  NOT NULL,
    PRIMARY KEY (profile_id, item_id),
    CONSTRAINT game_owned_items_category_check CHECK (category IN ('frame', 'emblem', 'title', 'name'))
);

CREATE UNIQUE INDEX game_owned_items_equipped_idx ON game_owned_items (profile_id, category) WHERE equipped;
