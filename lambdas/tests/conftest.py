"""DB 테스트 공통: Testcontainers PostgreSQL 16에 backend의 Flyway SQL(V1~)을 순서대로 적용하고 flyway_schema_history에 남긴다.

로컬 개발 DB(docker compose)는 쓰지 않는다. Docker Desktop이 켜져 있어야 한다.
"""

import json
import re
from pathlib import Path

import pg8000.native
import pytest

from common import storage

LAMBDAS_DIR = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = LAMBDAS_DIR.parent / "backend/src/main/resources/db/migration"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
PREDICT_ROLE_SQL = LAMBDAS_DIR.parent / "infra" / "sql" / "predict-role.sql"
PREDICT_TEST_PASSWORD = "predict-test-only-password"


def migration_files():
    files = sorted(MIGRATIONS_DIR.glob("V*__*.sql"), key=lambda p: int(re.match(r"V(\d+)__", p.name).group(1)))
    assert files, f"no migrations in {MIGRATIONS_DIR}"
    return files


def split_sql(text):
    """세미콜론으로 문장을 나눈다. '...' 문자열과 -- 주석 안의 세미콜론은 무시한다 (pg8000은 한 번에 한 문장)."""
    statements, current, i, in_string = [], [], 0, False
    while i < len(text):
        ch = text[i]
        if in_string:
            current.append(ch)
            if ch == "'":
                if text[i + 1:i + 2] == "'":
                    current.append("'")
                    i += 1
                else:
                    in_string = False
        elif ch == "'":
            in_string = True
            current.append(ch)
        elif text.startswith("--", i):
            end = text.find("\n", i)
            i = len(text) if end == -1 else end
            continue
        elif ch == ";":
            statements.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return [s for s in statements if s]


def record_migrations(con):
    """Flyway가 남기는 이력 표를 같은 이름·열로 만든다 (load-to-rds가 연결하자마자 적용된 버전을 확인한다)."""
    con.run("CREATE TABLE flyway_schema_history (installed_rank integer PRIMARY KEY, version varchar(50), "
            "description varchar(200) NOT NULL, type varchar(20) NOT NULL, script varchar(1000) NOT NULL, "
            "checksum integer, installed_by varchar(100) NOT NULL, installed_on timestamp NOT NULL DEFAULT now(), "
            "execution_time integer NOT NULL, success boolean NOT NULL)")
    for rank, path in enumerate(migration_files(), start=1):
        version, description = re.match(r"V(\d+)__(.+)\.sql$", path.name).groups()
        con.run("INSERT INTO flyway_schema_history (installed_rank, version, description, type, script, "
                "installed_by, execution_time, success) VALUES (:r, :v, :d, 'SQL', :s, 'test', 0, true)",
                r=rank, v=version, d=description.replace("_", " "), s=path.name)


@pytest.fixture(scope="session")
def pg():
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:16", username="test", password="test", dbname="epl") as container:
        settings = {
            "host": container.get_container_host_ip(),
            "port": int(container.get_exposed_port(5432)),
            "user": "test",
            "password": "test",
            "database": "epl",
        }
        con = pg8000.native.Connection(**settings)
        try:
            for path in migration_files():
                for statement in split_sql(path.read_text(encoding="utf-8")):
                    con.run(statement)
            record_migrations(con)
        finally:
            con.close()
        yield settings


@pytest.fixture
def connect(pg):
    """load_to_rds.handler에 넘기는 연결 함수. 테스트가 끝나면 적재 테이블을 비운다.

    teams는 시드 그대로, predictions·prediction_history·lineups 등 matches를 가리키는 표는 CASCADE로 함께 비운다.
    model_results는 FK가 없어 따로 비운다.
    """
    def factory():
        return pg8000.native.Connection(**pg)

    yield factory
    con = factory()
    try:
        con.run("TRUNCATE matches, standings, collection_runs, players, fduk_results, team_elo, model_results, "
                "news_articles, transfers, player_careers RESTART IDENTITY CASCADE")
    finally:
        con.close()


def psql_statements(text):
    """psql -f처럼 문장 단위로: 세미콜론으로 나누되 $$ 안과 -- 주석 줄은 건너뛴다."""
    out, current, in_dollar = [], [], False
    for line in text.splitlines():
        stripped = line.strip()
        if not in_dollar and stripped.startswith("--"):
            continue
        if stripped.count("$$") % 2 == 1:
            in_dollar = not in_dollar
        current.append(line)
        if not in_dollar and stripped.endswith(";"):
            out.append("\n".join(current).strip().rstrip(";"))
            current = []
    return [s for s in out if s]


def run_sql_file(con, path):
    for statement in psql_statements(path.read_text(encoding="utf-8")):
        con.run(statement)


@pytest.fixture
def predict_role(pg, connect):
    """infra/sql/predict-role.sql을 소유자로 두 번(다시 실행해도 되는지) 실행하고 epl_predict 접속 설정을 준다 (9-b)."""
    admin = connect()
    try:
        for _ in range(2):
            run_sql_file(admin, PREDICT_ROLE_SQL)
        admin.run(f"ALTER ROLE epl_predict PASSWORD '{PREDICT_TEST_PASSWORD}'")
    finally:
        admin.close()
    return {**pg, "user": "epl_predict", "password": PREDICT_TEST_PASSWORD}


@pytest.fixture
def query(connect):
    def run(sql, **params):
        con = connect()
        try:
            return con.run(sql, **params)
        finally:
            con.close()

    return run


@pytest.fixture
def store(tmp_path):
    return storage.LocalStorage(tmp_path)


class LambdaContext:
    """Lambda context 흉내: 남은 실행 시간(초)을 테스트가 정하고, timed(fetch, 초)로 호출마다 줄인다."""

    def __init__(self, seconds):
        self.seconds = seconds

    def get_remaining_time_in_millis(self):
        return int(self.seconds * 1000)

    def timed(self, fetch, seconds_per_call):
        def wrapped(*args, **kwargs):
            self.seconds -= seconds_per_call
            return fetch(*args, **kwargs)
        return wrapped


def fixture_json(name, folder="football-data"):
    return json.loads((FIXTURES_DIR / folder / name).read_text(encoding="utf-8"))


def fixture_bytes(relative):
    return (FIXTURES_DIR / relative).read_bytes()


@pytest.fixture(autouse=True)
def no_elo_unless_marked(request, monkeypatch):
    """적재 뒤 Elo 기준선(load_to_rds/elo_baseline.py)은 @pytest.mark.elo 테스트에서만 돈다.

    기존 적재 테스트는 collection_runs 행·ERROR 로그를 세므로, 계수·과거 표가 없는 상태의 Elo 실패가
    섞이지 않게 끈다.
    """
    if request.node.get_closest_marker("elo") is None:
        from load_to_rds import elo_baseline

        monkeypatch.setattr(elo_baseline, "maybe_run", lambda con, **kwargs: None)


@pytest.fixture(autouse=True)
def no_lineups_unless_marked(request, monkeypatch):
    """적재 뒤 예상 선발(load_to_rds/predicted_lineups.py)은 @pytest.mark.lineups 테스트에서만 돈다.

    Elo와 같은 이유: 기존 적재 테스트가 세는 collection_runs 행에 predicted-lineups 행이 섞이지 않게 끈다.
    """
    if request.node.get_closest_marker("lineups") is None:
        from load_to_rds import predicted_lineups

        monkeypatch.setattr(predicted_lineups, "maybe_run", lambda con, **kwargs: None)
