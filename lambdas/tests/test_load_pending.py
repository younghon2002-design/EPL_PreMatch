"""load-to-rds pending 모드 (load_to_rds/pending.py): 고르기·순서·다시 적재·재시도 상한·남은 시간·요약 로그.

collection_runs는 Testcontainers PostgreSQL 16에 쓰고, 적재 함수는 가짜(fake_loaders)로 바꿔 순서와 경고를 정한다.
마지막 테스트 하나는 진짜 적재 함수로 football-data 원본을 넣는다.
"""

import logging
from datetime import datetime, timedelta, timezone

import pytest

from common import storage
from conftest import LambdaContext, fixture_json
from load_to_rds import handler as loader
from load_to_rds import pending
from load_to_rds.base import LoadResult, ParseError, Rows

NOW = datetime(2026, 11, 21, 18, 0, tzinfo=timezone.utc)


def at(hours_ago, minute=0):
    return NOW - timedelta(hours=hours_ago) + timedelta(minutes=minute)


class Order(list):
    state = None


@pytest.fixture
def loaded(monkeypatch):
    """가짜 적재 함수: 적재한 (source, key)를 순서대로 남긴다. 원본 payload로 동작을 정한다:
    fail → ParseError, warnings → 그 경고, collectorFailed → 수집 실패 묶음(넣은 것 없음), seconds → context 시간을 쓴다."""
    order = Order()
    state = {"context": None}

    def make(source):
        def parse(payload):
            if payload.get("fail"):
                raise ParseError("broken raw")
            run = {"status": "failed"} if payload.get("collectorFailed") else None
            return Rows([payload], collector_run=run)

        def upsert(con, rows):
            payload = rows[0]
            order.append((source, payload["key"]))
            if state["context"] is not None:
                state["context"].seconds -= payload.get("seconds", 0)
            return LoadResult(0 if payload.get("collectorFailed") else 1, warnings=payload.get("warnings", {}))

        return loader.Loader("collect-test", parse, upsert)

    monkeypatch.setattr(loader, "LOADERS", {source: make(source) for source in pending.LOAD_ORDER})
    order.state = state
    return order


def save(store, source, when, **payload):
    key = storage.raw_key(source, when)
    return storage.save_raw(store, source, {"key": key, **payload}, when)


def run(store, connect, context=None, **event):
    return loader.handler({"mode": "pending", **event}, context, store=store, connect=connect, now=NOW)


def keys(order):
    return [key for _, key in order]


def test_loads_every_source_in_readme_order_and_each_source_by_time(store, connect, loaded):
    saved = [save(store, "api-football-lineups", at(1)), save(store, "fpl-history", at(3)),
             save(store, "fpl-history", at(2)), save(store, "football-data-matches", at(1)),
             save(store, "fpl-bootstrap", at(1)), save(store, "api-football-fixtures", at(1)),
             save(store, "football-data-uk-e0", at(1)), save(store, "fpl-fixtures", at(1)),
             save(store, "football-data-standings", at(1))]

    result = run(store, connect)

    assert [s for s, _ in loaded] == ["football-data-matches", "football-data-standings", "fpl-bootstrap",
                                      "fpl-fixtures", "fpl-history", "fpl-history", "football-data-uk-e0",
                                      "api-football-fixtures", "api-football-lineups"]
    assert keys(loaded)[4:6] == [saved[1], saved[2]]  # 같은 source는 시각 순
    assert (result["status"], result["loaded"], result["failed"], result["pendingLeft"]) == ("success", 9, 0, 0)


def test_keys_already_loaded_are_not_loaded_again(store, connect, loaded, query):
    save(store, "fpl-history", at(2))
    save(store, "football-data-matches", at(2))
    run(store, connect)
    loaded.clear()

    result = run(store, connect)

    assert loaded == [] and result["loaded"] == 0 and result["status"] == "success"
    # 시작할 때 key를 넣고, 끝난 적재는 skippedBy를 남긴다
    assert query("SELECT count(*) FROM collection_runs WHERE details ? 'key' AND details ? 'skippedBy'")[0][0] == 2


def test_snapshot_sources_load_only_the_newest_key_newer_than_the_last_load(store, connect, loaded):
    save(store, "football-data-matches", at(6))
    save(store, "football-data-matches", at(4))
    newest = save(store, "football-data-matches", at(2))
    run(store, connect)
    assert keys(loaded) == [newest]

    loaded.clear()
    save(store, "football-data-matches", at(3))  # 완료한 것보다 오래된 원본만 새로 생김: 넣지 않는다
    run(store, connect)
    assert loaded == []

    newer = save(store, "football-data-matches", at(1))
    run(store, connect)
    assert keys(loaded) == [newer]


def test_incremental_sources_load_every_new_key(store, connect, loaded):
    bundles = [save(store, "api-football-fixtures", at(h)) for h in (5, 3, 1)]
    run(store, connect)
    assert keys(loaded) == bundles


def test_fixtures_with_missing_fpl_starters_are_reloaded_once_after_a_new_history_load(store, connect, loaded):
    gap = save(store, "api-football-fixtures", at(5), warnings={"noFplStarters": 2})
    save(store, "api-football-fixtures", at(4), warnings={"unmappedStarters": 1})
    save(store, "fpl-history", at(6))
    run(store, connect)
    assert len(loaded) == 3

    # 새 fpl-history가 없으면 다시 적재하지 않는다
    loaded.clear()
    assert run(store, connect)["reloaded"] == 0 and loaded == []

    history = save(store, "fpl-history", at(1))
    result = run(store, connect)
    assert loaded == [("fpl-history", history), ("api-football-fixtures", gap)]
    assert result["reloaded"] == 1
    assert [r["reload"] for r in result["results"]] == [False, True]

    loaded.clear()
    assert run(store, connect)["reloaded"] == 0 and loaded == []


def test_a_failing_key_is_tried_three_times_then_given_up(store, connect, loaded, caplog):
    broken = save(store, "fpl-history", at(2), fail=True)
    good = save(store, "fpl-history", at(1))

    with caplog.at_level(logging.INFO, logger="load_to_rds.pending"):
        first = run(store, connect)
    assert (first["status"], first["failed"], first["failedKeys"], first["loaded"]) == ("failed", 1, [broken], 1)
    batch = [r for r in caplog.records if r.getMessage().startswith("load_batch")]
    assert batch[-1].levelno == logging.ERROR and batch[-1].loadBatch["failed"] == 1

    for _ in range(2):
        assert run(store, connect)["failed"] == 1
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="load_to_rds.pending"):
        fourth = run(store, connect)
    assert (fourth["failed"], fourth["gaveUp"], fourth["gaveUpKeys"]) == (0, 1, [broken])
    assert fourth["status"] == "partial"
    batch = [r for r in caplog.records if r.getMessage().startswith("load_batch")]
    assert batch[-1].levelno == logging.WARNING
    assert keys(loaded).count(broken) == 0 and keys(loaded) == [good]


def test_a_collector_failure_bundle_counts_as_loaded(store, connect, loaded, query):
    key = save(store, "api-football-fixtures", at(2), collectorFailed=True)
    first = run(store, connect)
    assert first["collectorFailed"] == 1 and first["failed"] == 0
    loaded.clear()
    assert run(store, connect)["loaded"] == 0 and loaded == []
    assert query("SELECT status FROM collection_runs WHERE details->>'key' = :k", k=key) == [["failed"]]


def test_a_recent_running_row_is_left_alone_and_a_stale_one_counts_as_an_attempt(store, connect, loaded, query):
    busy = save(store, "fpl-history", at(2))
    dead = save(store, "fpl-history", at(1))
    for key, minutes in ((busy, 5), (dead, 20)):
        query("INSERT INTO collection_runs (source, started_at, status, details) VALUES ('collect-fpl-history', "
              "now() - make_interval(mins => :m), 'running', jsonb_build_object('key', CAST(:k AS text)))",
              m=minutes, k=key)

    result = run(store, connect)

    assert keys(loaded) == [dead]
    assert result["staleRunning"] == 1 and result["status"] == "partial"


def test_a_running_row_names_its_key_from_the_start(store, connect, loaded, monkeypatch):
    # 시간 초과로 끝나지 않은 행도 어느 원본인지 보여야 오래된 running을 시도로 셀 수 있다
    seen = []
    fake = loader.LOADERS["fpl-history"]

    def upsert(con, rows):
        seen.extend(con.run("SELECT details->>'key' FROM collection_runs WHERE status = 'running'"))
        return fake.upsert(con, rows)

    monkeypatch.setitem(loader.LOADERS, "fpl-history", loader.Loader("collect-test", fake.parse, upsert))
    key = save(store, "fpl-history", at(1))
    run(store, connect)
    assert seen == [[key]]


def test_no_new_key_starts_with_less_than_two_minutes_left(store, connect, loaded):
    for h in (3, 2, 1):
        save(store, "fpl-history", at(h), seconds=100)
    context = LambdaContext(250)
    loaded.state["context"] = context

    result = run(store, connect, context)

    assert len(loaded) == 2  # 250 → 150 → 50초 남음
    assert (result["pendingLeft"], result["status"]) == (1, "partial")
    assert "120s" in result["stoppedBy"]


def test_later_sources_count_as_pending_when_time_runs_out(store, connect, loaded):
    save(store, "football-data-matches", at(1))
    save(store, "api-football-lineups", at(1))
    result = run(store, connect, LambdaContext(100))
    assert loaded == [] and result["pendingLeft"] == 2


def test_only_keys_inside_the_window_are_looked_at(store, connect, loaded):
    save(store, "fpl-history", NOW - timedelta(days=3))
    inside = save(store, "fpl-history", NOW - timedelta(days=1))
    run(store, connect, days=2)
    assert keys(loaded) == [inside]


def test_sources_limit_the_run_to_those_sources_in_load_order(store, connect, loaded):
    history = save(store, "fpl-history", NOW - timedelta(days=5))
    matches = save(store, "football-data-matches", NOW - timedelta(days=5, hours=1))
    save(store, "football-data-standings", NOW - timedelta(days=5))
    save(store, "api-football-fixtures", NOW - timedelta(days=5))
    result = run(store, connect, days=8, sources=["fpl-history", "football-data-matches"])
    assert loaded == [("football-data-matches", matches), ("fpl-history", history)]
    assert result["sources"] == ["football-data-matches", "fpl-history"] and result["loaded"] == 2
    # 다른 원본 종류는 그대로 남아 다음 실행이 적재한다
    assert run(store, connect, days=8)["loaded"] == 2


def test_load_order_covers_every_loader():
    assert sorted(pending.LOAD_ORDER) == sorted(loader.LOADERS)
    assert pending.SNAPSHOT_SOURCES < set(pending.LOAD_ORDER)
    assert pending.LOAD_ORDER.index("fpl-history") < pending.LOAD_ORDER.index("api-football-fixtures")
    # 팀원 모델 결과는 맨 뒤: 예측은 경기(football-data-matches)가 먼저 있어야 팀 쌍으로 찾고, 결과 JSON은 예측 이력의
    # fixture_id로 경기 ID를 붙인다. 예측은 모든 계산(증분), 결과 JSON은 가장 새 것(스냅숏)
    assert pending.LOAD_ORDER[-4:] == ("model-predictions", "model-ratings", "model-simulation", "model-performance")
    assert "model-predictions" not in pending.SNAPSHOT_SOURCES
    assert {"model-ratings", "model-simulation", "model-performance"} < pending.SNAPSHOT_SOURCES


def _no_connect():
    raise AssertionError("should not connect")


@pytest.mark.parametrize("event", [{"mode": "pending", "days": 0}, {"mode": "pending", "days": 61},
                                   {"mode": "pending", "days": "2"}, {"mode": "pending", "days": True},
                                   {"mode": "pending", "entryPoint": "cron"}, {"mode": "pending", "dayz": 2},
                                   {"mode": "pending", "sources": []}, {"mode": "pending", "sources": "fpl-history"},
                                   {"mode": "pending", "sources": ["nope"]},
                                   {"mode": "pending", "sources": ["fpl-history", "fpl-history"]},
                                   {"mode": "latest"}])
def test_bad_pending_events_fail_before_connecting(store, event):
    with pytest.raises(loader.LoadError):
        loader.handler(event, None, store=store, connect=_no_connect)


def test_pending_with_the_real_loader(store, connect, query):
    save_at = NOW - timedelta(hours=1)
    storage.save_raw(store, "football-data-matches", fixture_json("matches_2026.json"), save_at)
    result = loader.handler({"mode": "pending", "entryPoint": "schedule"}, None, store=store, connect=connect,
                            now=NOW)
    assert (result["status"], result["success"], result["entryPoint"]) == ("success", 1, "schedule")
    assert query("SELECT count(*) FROM matches")[0][0] == 6
