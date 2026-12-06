"""infra/sql/loader-role.sql: epl_loader는 적재에 필요한 권한만 갖는다 (8-a, 최소 권한).

Testcontainers PostgreSQL 16에 마이그레이션 소유자(test)로 파일을 두 번 실행하고(다시 실행해도 되는지),
epl_loader로 접속해 적재는 되고 지우기·테이블 만들기는 거절되는지 본다. 비밀번호는 테스트용 값만 쓴다.
"""

import ast
import re
from datetime import timedelta

import pg8000.native
import pytest

from common import storage
from conftest import LAMBDAS_DIR, fixture_json
from load_to_rds import handler as loader
from load_to_rds import news
from test_collect_news_handler import ALL_TITLES, NOW, env, run as collect  # noqa: F401

SQL_FILE = LAMBDAS_DIR.parent / "infra" / "sql" / "loader-role.sql"
TEST_PASSWORD = "loader-test-only-password"
INSUFFICIENT_PRIVILEGE = "42501"


def statements(text):
    """세미콜론으로 나누되 $$ 안과 -- 주석은 건너뛴다 (psql -f와 같은 문장 단위)."""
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


@pytest.fixture
def loader_connect(pg, connect):
    admin = connect()
    try:
        for _ in range(2):  # 다시 실행해도 된다
            for statement in statements(SQL_FILE.read_text(encoding="utf-8")):
                admin.run(statement)
        admin.run(f"ALTER ROLE epl_loader PASSWORD '{TEST_PASSWORD}'")
    finally:
        admin.close()

    def factory():
        return pg8000.native.Connection(**{**pg, "user": "epl_loader", "password": TEST_PASSWORD})

    return factory


def sqlstate(error):
    return error.args[0].get("C") if error.args and isinstance(error.args[0], dict) else None


def test_the_loader_role_can_load(store, loader_connect, query):
    key = storage.save_raw(store, "football-data-matches", fixture_json("matches_2026.json"))
    result = loader.handler({"source": "football-data-matches", "key": key}, None, store=store, connect=loader_connect)
    assert result["status"] == "success" and query("SELECT count(*) FROM matches")[0][0] == 6


@pytest.mark.parametrize("sql", ["DELETE FROM matches", "TRUNCATE collection_runs", "CREATE TABLE stolen (x int)",
                                 "DROP TABLE standings", "ALTER TABLE matches ADD COLUMN x int"])
def test_the_loader_role_cannot_delete_or_change_the_schema(loader_connect, sql):
    con = loader_connect()
    try:
        with pytest.raises(pg8000.native.DatabaseError) as raised:
            con.run(sql)
    finally:
        con.close()
    assert sqlstate(raised.value) == INSUFFICIENT_PRIVILEGE or "must be owner" in str(raised.value)


@pytest.mark.parametrize("sql", ["SELECT count(*) FROM game_profiles", "SELECT token_hash FROM game_sessions",
                                 "UPDATE game_profiles SET balance = balance + 1000",
                                 "INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after) "
                                 "VALUES (1, now(), 'join', 'x', 1, 1)",
                                 "SELECT nextval('game_profiles_profile_id_seq')"])
def test_the_loader_role_has_no_access_to_the_game_tables(loader_connect, sql):
    # C2(V11): 게임 테이블은 웹 서버만 쓴다. loader-role.sql이 GRANT ON ALL TABLES 뒤에 game_*에서 권한을 뺀다
    con = loader_connect()
    try:
        with pytest.raises(pg8000.native.DatabaseError) as raised:
            con.run(sql)
    finally:
        con.close()
    assert sqlstate(raised.value) == INSUFFICIENT_PRIVILEGE


@pytest.mark.parametrize("sql", ["UPDATE best_xi_rounds SET top_points = top_points WHERE false",
                                 "UPDATE best_xi_players SET points = points WHERE false"])
def test_the_loader_role_cannot_change_a_stored_best_xi(loader_connect, sql):
    # V17 베스트 11은 한 번 넣고 고정한다(의도 3): loader-role.sql이 두 표의 UPDATE를 뺀다. 행이 없어도 권한에서 거절된다
    con = loader_connect()
    try:
        with pytest.raises(pg8000.native.DatabaseError) as raised:
            con.run(sql)
    finally:
        con.close()
    assert sqlstate(raised.value) == INSUFFICIENT_PRIVILEGE


def test_the_loader_role_can_insert_best_xi_and_update_ratings(loader_connect):
    # 베스트 11은 INSERT ... ON CONFLICT DO NOTHING(INSERT 권한)만, 평점은 더 새 원본으로 덮으므로 UPDATE도 된다
    con = loader_connect()
    try:
        con.run("INSERT INTO best_xi_rounds (season, round, top_player_id, top_player_fpl_code, top_points, deadline_at, "
                "fetched_at, source_key) SELECT 2026, 1, 1, 1, 1, now(), now(), 'k' WHERE false "
                "ON CONFLICT DO NOTHING RETURNING round")
        con.run("UPDATE match_player_ratings SET rating = rating WHERE false")
    finally:
        con.close()


def test_the_loader_role_can_load_news(store, loader_connect, query):
    # 11-26 AWS: news 적재가 30일 지난 기사를 지우려다 'permission denied for table news_articles'로 실패했다
    collected, _ = collect(store)
    query("INSERT INTO news_articles (article_id, source, title, url, published_at) VALUES "
          "(repeat('a', 64), 'bbc', 'old', 'https://example.invalid/old', :at)", at=NOW - timedelta(days=400))
    result = loader.handler({"source": news.SOURCE, "key": collected["key"]}, None, store=store, connect=loader_connect)
    assert result["status"] == "success" and result["upserted"] == ALL_TITLES
    assert query("SELECT count(*) FROM news_articles")[0][0] == ALL_TITLES + 1  # 옛 기사도 그대로


def test_the_loader_role_can_clear_thumbnails(store, loader_connect, query, monkeypatch):
    # 끄는 스위치(NEWS_THUMBNAILS=off)는 UPDATE만 쓴다: epl_loader로 된다
    collected, _ = collect(store)
    loader.handler({"source": news.SOURCE, "key": collected["key"]}, None, store=store, connect=loader_connect)
    assert query("SELECT count(*) FROM news_articles WHERE thumbnail_url IS NOT NULL")[0][0] == 1
    monkeypatch.setenv("NEWS_THUMBNAILS", "off")
    result = loader.handler({"source": news.SOURCE, "key": collected["key"]}, None, store=store, connect=loader_connect)
    assert result["status"] == "success" and result["thumbnailsCleared"] == 1


def test_the_loader_role_can_clear_pictures_whose_host_is_not_allowed(store, loader_connect, query):
    # 허용 밖 사진 지우기(11-27)도 UPDATE만 쓴다
    collected, _ = collect(store)
    query("INSERT INTO news_articles (article_id, source, title, url, published_at, thumbnail_url) VALUES "
          "(repeat('c', 64), 'bbc', 'bbc odd', 'https://example.invalid/bbc-odd', :at, 'https://e0.365dm.com/odd.jpg')",
          at=NOW - timedelta(days=10))
    result = loader.handler({"source": news.SOURCE, "key": collected["key"]}, None, store=store, connect=loader_connect)
    assert result["status"] == "success" and result["thumbnailsNotAllowed"] == 1


DELETING_SQL = re.compile(r"\bDELETE\s+FROM\b|\bTRUNCATE\b|\bDROP\s+TABLE\b", re.IGNORECASE)


def test_loader_code_sends_no_delete():
    # epl_loader에는 DELETE·TRUNCATE·DDL 권한이 없다: 적재 코드의 SQL 문자열에 그런 문장이 있으면 AWS에서만 실패한다
    found = []
    for path in sorted((LAMBDAS_DIR / "load_to_rds").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and DELETING_SQL.search(node.value):
                found.append(f"{path.name}:{node.lineno}")
    assert found == []


def test_the_sql_file_holds_no_password():
    text = SQL_FILE.read_text(encoding="utf-8").lower()
    assert "password '" not in text and "password=" not in text
