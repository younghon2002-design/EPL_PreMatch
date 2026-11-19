-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V9부터 새 파일로
-- 기준: docs/intent/stage-6-elo-baseline.md (Elo 기준선 elo-baseline-v1)

-- fduk_results: football-data.co.uk E0 CSV의 과거 시즌 결과 (2011/12~2025/26, 시즌마다 380경기).
-- Elo 기준선의 입력으로만 쓴다. 화면 일정(matches)은 건드리지 않는다(이번 시즌은 matches에서 읽는다).
-- 팀은 football-data.co.uk 표기 그대로 저장한다(teams.fduk_name과 같은 표기). 위건·스완지처럼 teams에 없는 팀이 있어 FK를 걸지 않는다.
-- 적재: load_to_rds의 football-data-uk-history 원본(15시즌 묶음 하나). 배당·xG 등 다른 열은 원본 묶음에만 남는다
CREATE TABLE fduk_results (
    season      smallint    NOT NULL,
    match_date  date        NOT NULL,
    home_name   varchar(50) NOT NULL,
    away_name   varchar(50) NOT NULL,
    home_score  smallint    NOT NULL CHECK (home_score >= 0),
    away_score  smallint    NOT NULL CHECK (away_score >= 0),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (season, home_name, away_name),
    CHECK (home_name <> away_name)
);

COMMENT ON TABLE fduk_results IS 'football-data.co.uk E0 과거 시즌 결과(Elo 기준선 입력). season은 시작 연도(2025 = 25/26), match_date는 CSV의 영국 날짜, 팀 이름은 football-data.co.uk 표기(teams.fduk_name과 같은 표기, FK 없음)';

-- team_elo(V1)의 행 뜻을 적는다. 테이블은 바꾸지 않는다
COMMENT ON TABLE team_elo IS 'elo-baseline-v1(K=30, 홈 어드밴티지 60) Elo 이력. 행 = 그 팀이 rating_date(영국 날짜, Europe/London)에 치른 경기를 반영한 뒤의 값. 경기 전 값은 rating_date < 경기 날짜인 마지막 행이다(승격 첫 경기 전 상속값은 행이 없고 predictions.features에 있다). 팀원 모델 피처(K=20)와 다르다. 쓰는 곳: load_to_rds Elo 기준선';
