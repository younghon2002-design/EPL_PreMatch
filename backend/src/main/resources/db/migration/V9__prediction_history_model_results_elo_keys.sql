-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V10부터 새 파일로
-- 기준: docs/intent/stage-9a-model-link.md (팀원 모델 연동)

-- 1. Elo 기준선 features 키 이름 통일: homeElo·awayElo → eloHome·eloAway (eloDiff는 그대로).
-- 킥오프 지난 행을 포함한 모든 elo-baseline-v1 행. 값은 jsonb를 그대로 옮기고, 확률·predicted_at은 SET에 없어 그대로다.
-- 새 load_to_rds(V9 요구)가 같은 키로 쓰므로, 값이 같은 경기는 다시 쓰지 않는다(predicted_at 유지)
UPDATE predictions
SET features = (features - 'homeElo' - 'awayElo')
               || jsonb_build_object('eloHome', features -> 'homeElo', 'eloAway', features -> 'awayElo')
WHERE model_version = 'elo-baseline-v1' AND features -> 'homeElo' IS NOT NULL;

-- 2. 예측 이력: (경기, 모델, 계산 시각)마다 한 행. predictions(표시용, 경기·모델마다 한 행)는 덮어쓰므로 바뀐 기록은 여기에 남는다.
-- 팀원 파일(model-predictions)은 모든 계산을, Elo 기준선은 값이 바뀐 계산을 남긴다. 확률 CHECK는 predictions와 같다
CREATE TABLE prediction_history (
    match_id       integer      NOT NULL REFERENCES matches (match_id),
    model_version  varchar(40)  NOT NULL,
    predicted_at   timestamptz  NOT NULL,
    p_home         numeric(5,4) NOT NULL CHECK (p_home BETWEEN 0 AND 1),
    p_draw         numeric(5,4) NOT NULL CHECK (p_draw BETWEEN 0 AND 1),
    p_away         numeric(5,4) NOT NULL CHECK (p_away BETWEEN 0 AND 1),
    features       jsonb,
    fixture_id     integer,
    source_key     text,
    loaded_at      timestamptz  NOT NULL DEFAULT now(),
    PRIMARY KEY (match_id, model_version, predicted_at),
    CONSTRAINT prediction_history_sum_check CHECK (p_home + p_draw + p_away BETWEEN 0.999 AND 1.001)
);

CREATE INDEX idx_prediction_history_fixture_id ON prediction_history (fixture_id);

COMMENT ON TABLE prediction_history IS '예측 이력. 행 = (경기, 모델, 계산 시각 predicted_at)의 확률·features. 팀원 파일은 모든 계산, Elo 기준선은 값이 바뀐 계산을 남긴다. predictions의 모든 행은 같은 (match_id, model_version, predicted_at)의 이 표 행이 있다. 쓰는 곳: load_to_rds, 경기 상세 predictionHistory';
COMMENT ON COLUMN prediction_history.fixture_id IS '팀원 파일의 API-Football fixture_id (모델 결과 JSON의 fixtureId를 우리 match_id로 바꿀 때 쓴다). Elo·V9 이관 행은 NULL';
COMMENT ON COLUMN prediction_history.source_key IS '이 행을 넣은 원본 키 (raw/model-predictions/...). Elo·V9 이관 행은 NULL';
COMMENT ON COLUMN prediction_history.loaded_at IS '이 행이 DB에 들어온 시각. 늦게 올라온 킥오프 전 계산(predicted_at < kickoff_at <= loaded_at)을 구분한다. V9 이관 행은 predicted_at';

-- 3. 모델 결과 JSON (팀원 배치의 레이팅·시즌 시뮬레이션·재현 성적). payload는 파일 그대로이고, 팀 객체는 적재가 teams 값으로 덮고
-- fixtureId 옆에 우리 matchId를 붙인다. generated_at은 원본 키의 분(= 파일 이름의 계산 시각, 초는 버림)
CREATE TABLE model_results (
    kind           varchar(20)  NOT NULL CHECK (kind IN ('ratings', 'simulation', 'performance')),
    model_version  varchar(40)  NOT NULL,
    generated_at   timestamptz  NOT NULL,
    payload        jsonb        NOT NULL,
    source_key     text         NOT NULL,
    loaded_at      timestamptz  NOT NULL DEFAULT now(),
    PRIMARY KEY (kind, model_version, generated_at)
);

COMMENT ON TABLE model_results IS '팀원 모델 결과 파일(model-ratings·model-simulation·model-performance). API는 종류마다 generated_at이 가장 늦은 행을 준다';

-- 4. 지금 predictions 행을 이력의 첫 행으로 옮긴다 (predictions의 모든 행에 이력 행이 있게)
INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away, features, loaded_at)
SELECT match_id, model_version, predicted_at, p_home, p_draw, p_away, features, predicted_at
FROM predictions;
