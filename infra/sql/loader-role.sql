-- epl_loader: load_to_rds(Lambda)가 쓰는 DB 사용자. 읽기·넣기·고치기만 한다(DELETE·DDL 없음, 적재 코드 확인).
-- 비밀번호는 이 파일에 넣지 않는다. 다시 실행해도 된다.
--
-- EC2에서 마스터 사용자(Flyway 소유자)로 실행한다 (infra/ec2-deploy.md 'RDS로 옮기기'):
--   psql "host=<RDS 엔드포인트> port=5432 dbname=epl user=eplmaster sslmode=verify-full sslrootcert=/home/ec2-user/app/certs/global-bundle.pem" -f loader-role.sql
-- 그다음 같은 접속에서  \password epl_loader  로 .env.aws의 RDS_LOADER_PASSWORD 값을 넣는다(입력이 화면에 보이지 않는다).
-- 앞으로 Flyway가 만드는 테이블에도 같은 권한이 가도록 기본 권한은 이 파일을 실행한 사용자(=Flyway 소유자) 기준이다.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'epl_loader') THEN
        CREATE ROLE epl_loader LOGIN;
    END IF;
END
$$;

GRANT CONNECT ON DATABASE epl TO epl_loader;
GRANT USAGE ON SCHEMA public TO epl_loader;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO epl_loader;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO epl_loader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO epl_loader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO epl_loader;

-- C2 예측 게임 테이블(V11, game_*)은 웹 서버만 쓴다. 적재 코드는 이 테이블을 쓰지 않으므로 epl_loader에서 권한을 뺀다
-- (토큰·복구 코드 해시, 잔액). 위 GRANT ON ALL TABLES와 기본 권한이 다시 주므로 그 뒤에 둔다. 게임 테이블이 아직 없으면
-- (V11 전) 아무것도 하지 않는다. V11 배포 뒤 이 파일을 한 번 다시 실행한다(runbook 1-f)
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN SELECT c.relname, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'public' AND c.relkind IN ('r', 'S') AND c.relname LIKE 'game\_%'
    LOOP
        EXECUTE format('REVOKE ALL ON %s %I FROM epl_loader',
                       CASE r.relkind WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, r.relname);
    END LOOP;
END
$$;

-- 베스트 11 표(V17, best_xi_*)는 한 번 넣고 고치지 않는다(docs/intent/stage-best-xi-ratings.md 의도 3). 적재 코드는
-- INSERT ... ON CONFLICT DO NOTHING만 쓰고(INSERT 권한만 필요), DB에서도 고치지 못하게 UPDATE를 뺀다. 위 GRANT와
-- 기본 권한이 다시 주므로 그 뒤에 둔다. 표가 아직 없으면(V17 전) 아무것도 하지 않는다. V17 배포 뒤 이 파일을 한 번
-- 다시 실행한다(runbook 1-j)
DO $$
BEGIN
    IF to_regclass('public.best_xi_rounds') IS NOT NULL THEN
        REVOKE UPDATE ON best_xi_rounds FROM epl_loader;
    END IF;
    IF to_regclass('public.best_xi_players') IS NOT NULL THEN
        REVOKE UPDATE ON best_xi_players FROM epl_loader;
    END IF;
END
$$;
