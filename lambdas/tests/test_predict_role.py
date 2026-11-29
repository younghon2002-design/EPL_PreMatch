"""infra/sql/predict-role.sql: 예측 배치 Lambda의 DB 사용자 epl_predict는 모델 입력 네 테이블을 읽기만 한다 (9-b, 최소 권한).

Testcontainers PostgreSQL 16에 마이그레이션 소유자(test)로 파일을 두 번 실행하고(conftest predict_role), epl_predict로
접속해 팀원 RdsSource의 SQL 네 개는 되고, 쓰기·다른 테이블·새 테이블은 거절되는지 본다. 비밀번호는 테스트용 값만 쓴다.
"""

from datetime import datetime, timezone

import pg8000.native
import pytest

from conftest import PREDICT_ROLE_SQL, run_sql_file
from tools import model_ref

INSUFFICIENT_PRIVILEGE = "42501"
READ_ONLY_TRANSACTION = "25006"


def sqlstate(error):
    return error.args[0].get("C") if error.args and isinstance(error.args[0], dict) else None


@pytest.fixture
def predict_con(predict_role):
    con = pg8000.native.Connection(**predict_role)
    yield con
    con.close()


def test_the_model_queries_run_as_the_predict_role(predict_con, query):
    query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, "
          "away_score) VALUES (710001, 2026, 1, '2026-08-22T14:00:00Z', 57, 61, 'FINISHED', 2, 1)")
    query("INSERT INTO match_stats (match_id, home_stats, away_stats, fetched_at) VALUES (710001, "
          "'[{\"type\": \"expected_goals\", \"value\": \"1.82\"}]', '[{\"type\": \"expected_goals\", \"value\": 0.9}]', now())")
    sources = model_ref.load_module("sources")
    now = datetime(2026, 8, 20, tzinfo=timezone.utc)
    finished = predict_con.run(sources.SQL_FINISHED, season=2026)
    assert [(r[0], r[7], r[8]) for r in finished] == [(710001, 1.82, 0.9)]
    assert predict_con.run(sources.SQL_UPCOMING, season=2026, start=now, stop=now) == []
    assert len(predict_con.run(sources.SQL_SEASON, season=2026)) == 1
    assert predict_con.run(sources.SQL_WARMUP, first=2011, last=2015) == []


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM predictions", "SELECT count(*) FROM prediction_history", "SELECT count(*) FROM model_results",
    "SELECT count(*) FROM collection_runs", "SELECT count(*) FROM news_articles", "SELECT count(*) FROM game_profiles",
    "SELECT token_hash FROM game_sessions", "SELECT count(*) FROM flyway_schema_history",
    "SELECT nextval('game_profiles_profile_id_seq')",
], ids=["predictions", "history", "model_results", "runs", "news", "game_profiles", "game_sessions", "flyway", "sequence"])
def test_other_tables_are_not_readable(predict_con, sql):
    with pytest.raises(pg8000.native.DatabaseError) as raised:
        predict_con.run(sql)
    assert sqlstate(raised.value) == INSUFFICIENT_PRIVILEGE


@pytest.mark.parametrize("sql", [
    "INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status) "
    "VALUES (710009, 2026, 1, now(), 57, 61, 'TIMED')",
    "UPDATE teams SET name_ko = 'x' WHERE team_id = 57", "DELETE FROM fduk_results", "TRUNCATE match_stats",
    "CREATE TABLE stolen (x int)",
], ids=["insert", "update", "delete", "truncate", "create"])
def test_the_predict_role_cannot_write(predict_con, sql):
    with pytest.raises(pg8000.native.DatabaseError) as raised:
        predict_con.run(sql)
    # 기본 읽기 전용이 먼저 걸리거나(25006) 권한이 없다(42501). 읽기 전용을 끄고도 권한으로 막히는지 따로 본다
    assert sqlstate(raised.value) in (READ_ONLY_TRANSACTION, INSUFFICIENT_PRIVILEGE)
    predict_con.run("SET default_transaction_read_only = off")
    with pytest.raises(pg8000.native.DatabaseError) as raised:
        predict_con.run(sql)
    assert sqlstate(raised.value) == INSUFFICIENT_PRIVILEGE or "must be owner" in str(raised.value)


def test_read_only_by_default_and_few_connections(predict_con, query):
    assert predict_con.run("SHOW default_transaction_read_only") == [["on"]]
    assert query("SELECT rolconnlimit, rolsuper, rolcreaterole, rolcreatedb FROM pg_roles "
                 "WHERE rolname = 'epl_predict'") == [[3, False, False, False]]


def test_a_new_table_is_not_readable(predict_role, connect):
    admin = connect()
    try:
        admin.run("CREATE TABLE predict_role_probe (x int)")
        con = pg8000.native.Connection(**predict_role)
        try:
            with pytest.raises(pg8000.native.DatabaseError) as raised:
                con.run("SELECT * FROM predict_role_probe")
        finally:
            con.close()
        assert sqlstate(raised.value) == INSUFFICIENT_PRIVILEGE
    finally:
        admin.run("DROP TABLE predict_role_probe")
        admin.close()


def test_rerunning_removes_extra_grants(predict_role, connect):
    admin = connect()
    try:
        admin.run("GRANT SELECT ON predictions TO epl_predict")
        run_sql_file(admin, PREDICT_ROLE_SQL)
        assert admin.run("SELECT has_table_privilege('epl_predict', 'predictions', 'SELECT'), "
                         "has_table_privilege('epl_predict', 'matches', 'SELECT')") == [[False, True]]
    finally:
        admin.close()


def test_the_sql_file_holds_no_password():
    text = PREDICT_ROLE_SQL.read_text(encoding="utf-8").lower()
    assert "password '" not in text and "password=" not in text
