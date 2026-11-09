"""DB 테스트 공통: Testcontainers PostgreSQL 16에 backend의 Flyway SQL(V1~)을 순서대로 적용한다.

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
        finally:
            con.close()
        yield settings


@pytest.fixture
def connect(pg):
    """load_to_rds.handler에 넘기는 연결 함수. 테스트가 끝나면 적재 테이블을 비운다(teams는 시드 그대로)."""
    def factory():
        return pg8000.native.Connection(**pg)

    yield factory
    con = factory()
    try:
        con.run("TRUNCATE matches, standings, collection_runs, players RESTART IDENTITY CASCADE")
    finally:
        con.close()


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
