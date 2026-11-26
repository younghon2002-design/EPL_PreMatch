"""load-to-rds (football-data) upsert: Testcontainers PostgreSQL 16 + V1~V4."""

import copy
import json
from datetime import datetime, timezone

import pg8000.native
import pytest

from common import storage
from conftest import fixture_json
from load_to_rds import handler as loader
from load_to_rds.football_data import ParseError

AT1 = datetime(2026, 11, 8, 3, 0, tzinfo=timezone.utc)
AT2 = datetime(2026, 11, 8, 4, 0, tzinfo=timezone.utc)

MATCH_COLUMNS = ("match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score, "
                 "fpl_fixture_id, apifootball_fixture_id, home_xg, away_xg, xg_source")
STANDING_COLUMNS = ("season, team_id, position, played, won, draw, lost, goals_for, goals_against, goal_diff, points, "
                    "form")


def snapshot(query):
    return (query(f"SELECT {MATCH_COLUMNS} FROM matches ORDER BY match_id"),
            query(f"SELECT {STANDING_COLUMNS} FROM standings ORDER BY season, team_id"))


def runs(query):
    return query("SELECT source, status, item_count, error, finished_at IS NOT NULL FROM collection_runs "
                 "ORDER BY run_id")


def load(store, connect, source, payload, at=AT1):
    key = storage.save_raw(store, source, payload, at)
    return loader.handler({"source": source, "key": key}, None, store=store, connect=connect)


def test_loads_matches_and_records_a_success_run(store, connect, query):
    result = load(store, connect, "football-data-matches", fixture_json("matches_2026.json"))

    assert result["upserted"] == 6 and result["skipped"] == 0
    assert result["collector"] == "collect-football-data"
    row = query("SELECT season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score "
                "FROM matches WHERE match_id = 560542")[0]
    assert row == [2026, 1, datetime(2026, 8, 21, 19, 0, tzinfo=timezone.utc), 57, 1076, "FINISHED", 3, 0]
    assert query("SELECT count(*) FROM matches WHERE status = 'TIMED' AND home_score IS NULL")[0][0] == 3
    # source는 데이터를 만든 수집 함수 이름 (/api/meta/freshness와 dev-seed가 쓰는 이름)
    assert runs(query) == [["collect-football-data", "success", 6, None, True]]


def test_loading_the_same_file_twice_gives_the_same_rows(store, connect, query):
    key = storage.save_raw(store, "football-data-matches", fixture_json("matches_2026.json"), AT1)
    loader.handler({"source": "football-data-matches", "key": key}, None, store=store, connect=connect)
    first = snapshot(query)
    loader.handler({"source": "football-data-matches", "key": key}, None, store=store, connect=connect)
    assert snapshot(query) == first
    assert [r[1] for r in runs(query)] == ["success", "success"]


def test_reload_updates_results_but_keeps_columns_owned_by_other_sources(store, connect, query):
    payload = fixture_json("matches_2026.json")
    load(store, connect, "football-data-matches", payload)
    timed_id = next(m["id"] for m in payload["matches"] if m["status"] == "TIMED")
    query("UPDATE matches SET fpl_fixture_id = 123, apifootball_fixture_id = 456, home_xg = 1.23, away_xg = 0.45, "
          "xg_source = 'test' WHERE match_id = :id", id=timed_id)

    later = copy.deepcopy(payload)
    m = next(x for x in later["matches"] if x["id"] == timed_id)
    m["status"] = "FINISHED"
    m["score"]["fullTime"] = {"home": 2, "away": 2}
    load(store, connect, "football-data-matches", later, at=AT2)

    row = query("SELECT status, home_score, away_score, fpl_fixture_id, apifootball_fixture_id, home_xg::text, "
                "away_xg::text, xg_source FROM matches WHERE match_id = :id", id=timed_id)[0]
    assert row == ["FINISHED", 2, 2, 123, 456, "1.23", "0.45", "test"]


def test_loads_total_standings_with_form(store, connect, query):
    result = load(store, connect, "football-data-standings", fixture_json("standings_2026.json"))
    assert result["upserted"] == 4
    rows = query("SELECT team_id, position, played, points, goal_diff, form FROM standings WHERE season = 2026 "
                 "ORDER BY position")
    assert rows[0] == [57, 1, 9, 24, 9, "W,W,W,W,L"]
    assert len(rows) == 4
    assert runs(query) == [["collect-football-data", "success", 4, None, True]]


def test_rows_with_teams_not_in_teams_table_are_skipped_not_failed(store, connect, query):
    # 2025 시즌: 강등팀 West Ham(563)·Burnley(328)·Wolves(76)는 2026 teams에 없다
    matches = load(store, connect, "football-data-matches", fixture_json("matches_2025.json"))
    standings = load(store, connect, "football-data-standings", fixture_json("standings_2025.json"))

    assert (matches["upserted"], matches["skipped"], matches["unknownTeamIds"]) == (2, 2, [328, 563])
    assert (standings["upserted"], standings["skipped"], standings["unknownTeamIds"]) == (2, 3, [76, 328, 563])
    # 다른 적재와 같은 모양의 skippedBy·warnings
    assert (matches["skippedBy"], matches["warnings"]) == ({"unknownTeam": 2}, {})
    assert standings["skippedBy"] == {"unknownTeam": 3}
    assert query("SELECT count(*) FROM matches WHERE season = 2025")[0][0] == 2
    assert query("SELECT team_id FROM standings WHERE season = 2025 ORDER BY team_id") == [[57], [65]]
    assert [r[:3] for r in runs(query)] == [["collect-football-data", "success", 2],
                                           ["collect-football-data", "success", 2]]


def test_parse_failure_leaves_db_unchanged_and_records_failed_run(store, connect, query):
    load(store, connect, "football-data-matches", fixture_json("matches_2026.json"))
    before = snapshot(query)

    broken = copy.deepcopy(fixture_json("matches_2026.json"))
    broken["matches"][0]["score"]["fullTime"] = {"home": 9, "away": 9}  # 앞 행은 바뀌는 값
    del broken["matches"][3]["utcDate"]  # 뒤 행이 깨짐 → 파일 전체를 적재하지 않는다
    with pytest.raises(ParseError):
        load(store, connect, "football-data-matches", broken, at=AT2)

    assert snapshot(query) == before
    last = runs(query)[-1]
    assert last[:3] == ["collect-football-data", "failed", 0]
    assert "ParseError" in last[3] and "utcDate" in last[3]


def test_invalid_json_file_is_a_failed_run(store, connect, query, tmp_path):
    key = storage.raw_key("football-data-matches", AT1)
    (tmp_path / key).parent.mkdir(parents=True)
    (tmp_path / key).write_text("{not json", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        loader.handler({"source": "football-data-matches", "key": key}, None, store=store, connect=connect)
    assert runs(query)[0][:3] == ["collect-football-data", "failed", 0]
    assert query("SELECT count(*) FROM matches")[0][0] == 0


def test_db_error_mid_file_rolls_back_the_whole_file(store, connect, query):
    payload = copy.deepcopy(fixture_json("matches_2026.json"))
    payload["matches"][4]["matchday"] = 99999  # smallint 범위 밖: 파싱은 통과, 5번째 행 INSERT에서 실패
    with pytest.raises(Exception):
        load(store, connect, "football-data-matches", payload)
    assert query("SELECT count(*) FROM matches")[0][0] == 0
    assert runs(query)[0][1] == "failed"


def test_event_without_key_loads_the_latest_file(store, connect, query):
    old = fixture_json("matches_2026.json")
    new = copy.deepcopy(old)
    new["matches"][0]["score"]["fullTime"] = {"home": 4, "away": 0}
    storage.save_raw(store, "football-data-matches", old, AT1)
    latest = storage.save_raw(store, "football-data-matches", new, AT2)

    result = loader.handler({"source": "football-data-matches"}, None, store=store, connect=connect)
    assert result["key"] == latest
    assert query("SELECT home_score FROM matches WHERE match_id = 560542")[0][0] == 4


# 이벤트 검사 (DB 연결 전에 거른다)

def _no_connect():
    raise AssertionError("should not connect")


@pytest.mark.parametrize(("event", "error"), [
    ({"source": "rss-news"}, loader.LoadError),
    ({}, loader.LoadError),
    ({"source": "football-data-matches"}, loader.LoadError),  # 원본 없음
    ({"source": "football-data-matches", "key": "raw/football-data-standings/2026-11-08/0300.json"},
     loader.LoadError),
    ({"source": "football-data-matches", "key": "../../.env"}, storage.StorageError),
    ({"Records": [{"s3": {"object": {"key": "raw/rss-news/2026-11-08/0300.json"}}}]}, loader.LoadError),
])
def test_bad_events_fail_before_connecting(store, event, error):
    with pytest.raises(error):
        loader.handler(event, None, store=store, connect=_no_connect)


def test_s3_upload_event_resolves_source_from_key(store):
    key = "raw/football-data-standings/2026-11-08/0300.json"
    event = {"Records": [{"s3": {"object": {"key": key}}}]}
    assert loader.resolve(event, store) == ("football-data-standings", key)


# 스키마 확인 (V9 전 DB에 새 적재 코드를 돌리면 쓰기 전에 멈춘다)

def test_load_stops_before_writing_when_v9_is_not_applied(store, connect, query):
    # V9와 그 뒤(V10 뉴스 열 등)를 모두 적용 전으로 본다
    query("UPDATE flyway_schema_history SET success = false WHERE CAST(version AS integer) >= 9")
    try:
        with pytest.raises(loader.LoadError, match=r"DB schema is V8, load-to-rds needs V9 or later"):
            load(store, connect, "football-data-matches", fixture_json("matches_2026.json"))
    finally:
        query("UPDATE flyway_schema_history SET success = true WHERE CAST(version AS integer) >= 9")
    # running 행도, 데이터도 남지 않는다
    assert runs(query) == [] and query("SELECT count(*) FROM matches")[0][0] == 0
    assert load(store, connect, "football-data-matches", fixture_json("matches_2026.json"), AT2)["status"] == "success"


def test_load_stops_before_writing_without_flyway_history(store, connect, query):
    query("ALTER TABLE flyway_schema_history RENAME TO flyway_schema_history_hidden")
    try:
        with pytest.raises(loader.LoadError, match="flyway_schema_history not found"):
            load(store, connect, "football-data-matches", fixture_json("matches_2026.json"))
    finally:
        query("ALTER TABLE flyway_schema_history_hidden RENAME TO flyway_schema_history")
    assert runs(query) == [] and query("SELECT count(*) FROM matches")[0][0] == 0


class SchemaQueryFails:
    def __init__(self, code, message):
        self.error = pg8000.native.DatabaseError({"S": "ERROR", "C": code, "M": message})

    def run(self, sql, **params):
        raise self.error


@pytest.mark.parametrize(("code", "message"), [("42501", "permission denied for table flyway_schema_history"),
                                               ("57014", "canceling statement due to statement timeout")])
def test_other_schema_check_errors_are_not_reported_as_missing_migrations(code, message):
    # 예전에는 권한·시간 초과도 'flyway_schema_history not found: apply the migrations'로 보였다
    with pytest.raises(loader.LoadError) as raised:
        loader.check_schema(SchemaQueryFails(code, message))
    assert str(raised.value) == f"Could not read flyway_schema_history (SQLSTATE {code}): {message}"
