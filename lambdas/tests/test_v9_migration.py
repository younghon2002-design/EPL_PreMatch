"""V9 마이그레이션: Elo features 키 이름 변경(homeElo·awayElo → eloHome·eloAway)과 이력 이관.

V1~V8만 적용한 별도 데이터베이스(같은 Testcontainers 컨테이너)에 예전 키 행을 넣고 V9를 적용한다.
값·predicted_at이 그대로인지, 다른 모델 행·features 없는 행이 그대로인지, predictions마다 이력 행이 생기는지 본다.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pg8000.native
import pytest

from conftest import migration_files, split_sql

DB_NAME = "v9_check"
NOW = datetime.now(timezone.utc).replace(microsecond=0)
PAST = NOW - timedelta(days=10)                 # 킥오프 지난 경기
FUTURE = NOW + timedelta(days=3)


def version_of(path):
    return int(re.match(r"V(\d+)__", path.name).group(1))


def v9_statements():
    [path] = [p for p in migration_files() if version_of(p) == 9]
    return split_sql(path.read_text(encoding="utf-8"))


@pytest.fixture
def before_v9(pg):
    """V1~V8만 적용한 새 데이터베이스에 연결한다. 끝나면 지운다."""
    admin = pg8000.native.Connection(**pg)
    try:
        admin.run(f"DROP DATABASE IF EXISTS {DB_NAME}")
        admin.run(f"CREATE DATABASE {DB_NAME}")
    finally:
        admin.close()
    con = pg8000.native.Connection(**{**pg, "database": DB_NAME})
    try:
        for path in migration_files():
            if version_of(path) < 9:
                for statement in split_sql(path.read_text(encoding="utf-8")):
                    con.run(statement)
        yield con
    finally:
        con.close()
        admin = pg8000.native.Connection(**pg)
        try:
            admin.run(f"DROP DATABASE IF EXISTS {DB_NAME}")
        finally:
            admin.close()


def add_match(con, match_id, kickoff, status):
    con.run("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status) "
            "VALUES (:m, 2026, 1, :k, 57, 61, :s)", m=match_id, k=kickoff, s=status)


def add_prediction(con, match_id, model, predicted_at, features):
    con.run("INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at, features) "
            "VALUES (:m, :v, 0.4512, 0.2733, 0.2755, :t, CAST(:f AS jsonb))", m=match_id, v=model, t=predicted_at,
            f=None if features is None else json.dumps(features))


def rows(con, table):
    return {(r[0], r[1]): tuple(r[2:]) for r in con.run(
        f"SELECT match_id, model_version, p_home, p_draw, p_away, predicted_at, features FROM {table} ORDER BY 1, 2")}


def as_dict(features):
    return json.loads(features) if isinstance(features, str) else features


def test_v9_renames_only_the_elo_keys_and_keeps_values_and_times(before_v9):
    con = before_v9
    add_match(con, 1, PAST, "FINISHED")
    add_match(con, 2, FUTURE, "TIMED")
    add_match(con, 3, FUTURE, "SCHEDULED")
    old_past = {"homeElo": 1575.3, "awayElo": 1842.12, "eloDiff": -2.6682}
    old_future = {"homeElo": 1500, "awayElo": 1450.5, "eloDiff": 0.495}
    add_prediction(con, 1, "elo-baseline-v1", PAST - timedelta(hours=5), old_past)       # 킥오프 지난 행
    add_prediction(con, 2, "elo-baseline-v1", NOW - timedelta(hours=1), old_future)
    add_prediction(con, 3, "elo-baseline-v1", NOW - timedelta(hours=2), None)            # features 없는 행
    add_prediction(con, 2, "other-model-v1", NOW - timedelta(hours=3), {"homeElo": 1, "x": 2})   # 다른 모델은 그대로
    before = rows(con, "predictions")

    for statement in v9_statements():
        con.run(statement)

    after = rows(con, "predictions")
    assert set(after) == set(before)
    for key, (p_home, p_draw, p_away, predicted_at, _) in before.items():
        assert after[key][:4] == (p_home, p_draw, p_away, predicted_at)
    assert as_dict(after[(1, "elo-baseline-v1")][4]) == {"eloHome": 1575.3, "eloAway": 1842.12, "eloDiff": -2.6682}
    assert as_dict(after[(2, "elo-baseline-v1")][4]) == {"eloHome": 1500, "eloAway": 1450.5, "eloDiff": 0.495}
    assert after[(3, "elo-baseline-v1")][4] is None
    assert as_dict(after[(2, "other-model-v1")][4]) == {"homeElo": 1, "x": 2}
    # jsonb 숫자는 값 그대로 옮겨진다 (1842.12가 1842.1200 등으로 바뀌지 않음)
    assert con.run("SELECT features->>'eloAway' FROM predictions WHERE match_id = 1")[0][0] == "1842.12"


def test_v9_copies_every_prediction_into_the_history(before_v9):
    con = before_v9
    add_match(con, 1, PAST, "FINISHED")
    add_match(con, 2, FUTURE, "TIMED")
    add_prediction(con, 1, "elo-baseline-v1", PAST - timedelta(hours=5), {"homeElo": 1, "awayElo": 2, "eloDiff": 0})
    add_prediction(con, 2, "elo-baseline-v1", NOW - timedelta(hours=1), {"homeElo": 3, "awayElo": 4, "eloDiff": 0})
    add_prediction(con, 2, "other-model-v1", NOW - timedelta(hours=3), None)

    for statement in v9_statements():
        con.run(statement)

    assert rows(con, "prediction_history") == rows(con, "predictions")
    loaded = con.run("SELECT bool_and(loaded_at = predicted_at), bool_and(source_key IS NULL AND fixture_id IS NULL) "
                     "FROM prediction_history")
    assert loaded == [[True, True]]


def test_v9_tables_keep_the_prediction_checks(before_v9):
    con = before_v9
    for statement in v9_statements():
        con.run(statement)
    add_match(con, 1, FUTURE, "TIMED")
    with pytest.raises(pg8000.native.DatabaseError, match="prediction_history_sum_check"):
        con.run("INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away) "
                "VALUES (1, 'm', now(), 0.5, 0.3, 0.3)")
    with pytest.raises(pg8000.native.DatabaseError, match="model_results_kind_check"):
        con.run("INSERT INTO model_results (kind, model_version, generated_at, payload, source_key) "
                "VALUES ('other', 'm', now(), '{}', 'k')")
    # 합 범위는 predictions_sum_check와 같다 (0.999~1.001)
    con.run("INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away) "
            "VALUES (1, 'm', now(), 0.5, 0.3, 0.2001)")
    assert con.run("SELECT p_away FROM prediction_history") == [[Decimal("0.2001")]]
