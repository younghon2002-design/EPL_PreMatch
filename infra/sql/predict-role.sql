-- epl_predict: 예측 배치 Lambda(epl-predict-batch, 9-b)가 쓰는 읽기 전용 DB 사용자.
-- 팀원 모델(model/sources.py RdsSource)이 읽는 네 테이블만 SELECT한다. 쓰기·다른 테이블(게임·뉴스·예측)은 없다.
-- 비밀번호는 이 파일에 넣지 않는다. 다시 실행해도 된다(역할이 있으면 권한만 다시 맞춘다).
--
-- 마스터 사용자(Flyway 소유자)로 실행한다 (infra/runbook.md 1-g). 그다음 같은 인스턴스에서
--   psql -c '\password epl_predict'
-- 로 .env.aws의 RDS_PREDICT_PASSWORD 값을 넣는다(입력이 화면에 보이지 않고, psql이 해시해 보내 로그에 평문이 남지 않는다).
-- 기본 권한(ALTER DEFAULT PRIVILEGES)은 주지 않는다: 새 테이블은 저절로 읽히지 않는다. 모델이 읽는 표가 늘면 여기에 더한다.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'epl_predict') THEN
        CREATE ROLE epl_predict LOGIN;
    END IF;
END
$$;

-- 한 번 실행에 연결 2개(예측·결과 내보내기를 차례로), 예약과 session-start가 겹쳐도 넉넉하게
ALTER ROLE epl_predict CONNECTION LIMIT 3;
-- 서버 쪽에서도 기본은 읽기 전용 (RdsSource도 접속 직후 SET SESSION ... READ ONLY. 진짜 막는 것은 아래 권한)
ALTER ROLE epl_predict SET default_transaction_read_only = on;

GRANT CONNECT ON DATABASE epl TO epl_predict;
GRANT USAGE ON SCHEMA public TO epl_predict;
-- 예전에 더 준 것이 있으면 지우고 네 테이블만 다시 준다
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM epl_predict;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM epl_predict;
GRANT SELECT ON matches, teams, match_stats, fduk_results TO epl_predict;
