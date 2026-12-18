-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- C2 조합(폴더) 예측 (12-19, 팀원 요청): 한 번에 2경기 이상을 함께 저장하면 하나의 조합이 된다.
-- 참여 포인트는 조합에 한 번만 걸고, 보상 배수는 경기 배수를 곱한 값(소수 둘째 자리 버림, 계산 한도 ×40,000).
-- 모든 경기를 맞혀야 floor(참여 포인트 × 조합 배수)를 받는다. 하나라도 틀리면 그때 빗나감으로 끝난다.
-- 연기·취소된 경기는 조합에서 빠지고 남은 경기 배수로 다시 곱한다(남은 경기가 없으면 참여 포인트를 돌려주고 조합을 지운다).
-- 조합에 든 경기 예측(다리)은 game_picks에 그대로 한 행씩 둔다(combo_id가 있음). 다리의 stake는 조합의 참여 포인트와 같은 값을
-- 넣어 둘 뿐이고 돈은 조합 단위로만 움직인다(거래 내역 ref_key combo:<combo_id>, void-combo:<combo_id>).
-- 잠금 순서는 game_picks → game_combos(앱도 같은 트랜잭션에서 예측 행을 먼저 쓰고 조합 행을 쓴다). 3초 넘게 기다리면 실패(V20과 같은 이유).
-- 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py의 분할기).

SET LOCAL lock_timeout = '3s';

CREATE TABLE game_combos (
    combo_id    bigserial      PRIMARY KEY,
    profile_id  bigint         NOT NULL REFERENCES game_profiles (profile_id) ON DELETE CASCADE,
    stake       integer        NOT NULL,
    multiplier  numeric(10, 2) NOT NULL,
    status      varchar(7)     NOT NULL DEFAULT 'pending',
    payout      integer,
    picked_at   timestamptz    NOT NULL,
    settled_at  timestamptz,
    CONSTRAINT game_combos_stake_check CHECK (stake BETWEEN 10 AND 50000 AND stake % 10 = 0),
    CONSTRAINT game_combos_multiplier_check CHECK (multiplier > 0 AND multiplier <= 40000),
    CONSTRAINT game_combos_status_check CHECK (status IN ('pending', 'won', 'lost')),
    CONSTRAINT game_combos_settled_check
        CHECK ((status = 'pending' AND payout IS NULL AND settled_at IS NULL)
            OR (status <> 'pending' AND payout >= 0 AND settled_at IS NOT NULL))
);

CREATE INDEX game_combos_pending_idx ON game_combos (profile_id) WHERE status = 'pending';

-- 조합이 지워지면(남은 경기 없이 무효) 다리는 이미 지워진 뒤다. 프로필이 지워지면 둘 다 CASCADE
ALTER TABLE game_picks ADD COLUMN combo_id bigint REFERENCES game_combos (combo_id) ON DELETE CASCADE;

CREATE INDEX game_picks_combo_idx ON game_picks (combo_id) WHERE combo_id IS NOT NULL;
