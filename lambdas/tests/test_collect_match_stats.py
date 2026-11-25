"""collect_match_stats (가짜 API, DB 없음). 라인업은 실제 원본(아스널 42 - 코번트리 1346)의 선발을 쓴다."""

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from collect_match_stats import handler as collector
from common import api_football as af
from common import http, storage
from common.config import ConfigError
from conftest import LambdaContext, fixture_json

NOW = datetime(2026, 11, 9, 0, 30, tzinfo=timezone.utc)
REAL_LINEUPS = af.fixture_of(fixture_json("bundle.json", "api-football")["fixtures"]["1557367"])["lineups"]


def fixture(fid, status="FT", league=39, stats_teams=(42, 1346), starters=11):
    """다 온 경기가 기본. stats_teams·starters로 일부만 온 응답을 만든다."""
    lineups = copy.deepcopy(REAL_LINEUPS)
    for lu in lineups:
        lu["startXI"] = lu["startXI"][:starters]
    return {"fixture": {"id": fid, "date": "2026-11-08T14:00:00+00:00", "status": {"short": status}},
            "league": {"id": league, "season": 2026}, "teams": {"home": {"id": 42}, "away": {"id": 1346}},
            "lineups": lineups,
            "statistics": [{"team": {"id": t}, "statistics": [{"type": "Shots on Goal", "value": 3}]}
                           for t in stats_teams]}


def envelope(*fixtures, errors=None):
    return {"get": "fixtures", "parameters": {}, "errors": errors or [], "results": len(fixtures),
            "response": list(fixtures)}


class FakeApi:
    """(응답, 헤더)를 돌려준다. 응답 자리에 예외를 넣으면 그 호출에서 던진다.
    day_remaining을 주면 첫 응답의 남은 하루 호출 수이고 호출마다 1씩 준다."""

    def __init__(self, by_date=None, by_id=None, day_remaining=None):
        self.calls = []
        self.by_date = by_date or {}
        self.by_id = by_id or {}
        self.day_remaining = day_remaining

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        path = url.removeprefix(af.BASE_URL)
        if path.startswith("/fixtures?date="):
            body = self.by_date.get(path.split("=", 1)[1], envelope())
        else:
            body = self.by_id.get(int(path.split("=", 1)[1]), envelope())
        if isinstance(body, Exception):
            raise body
        left = None if self.day_remaining is None else self.day_remaining - len(self.calls) + 1
        return body, ({} if left is None else quota_headers(left))


def quota_headers(day_remaining):
    return {"x-ratelimit-requests-limit": "100", "x-ratelimit-requests-remaining": str(day_remaining),
            "x-ratelimit-limit": "10", "x-ratelimit-remaining": "9"}


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("APIFOOTBALL_KEY", "test-key")


def run(api, store, event=None, now=NOW):
    sleeps = []
    result = collector.handler(event or {}, None, fetch=api, sleep=sleeps.append, store=store, now=now)
    return result, sleeps


def test_default_queries_yesterday_and_today_and_fetches_finished_epl_only(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_date={
        "2026-11-08": envelope(fixture(1, "FT"), fixture(2, "NS"), fixture(3, "FT", league=140)),
        "2026-11-09": envelope(fixture(4, "AET")),
    }, by_id={1: envelope(fixture(1, "FT")), 4: envelope(fixture(4, "AET"))})
    result, sleeps = run(api, store)

    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == [
        "/fixtures?date=2026-11-08", "/fixtures?date=2026-11-09", "/fixtures?id=1", "/fixtures?id=4"]
    assert all(h["x-apisports-key"] == "test-key" for _, h in api.calls)
    assert len(sleeps) == 3 and all(s >= 6 for s in sleeps)
    assert result["saved"] == [1, 4] and result["calls"] == 4
    bundle = storage.load_raw(store, result["key"])
    assert sorted(bundle["fixtures"]) == ["1", "4"]
    assert [f["id"] for f in bundle["dateQueries"]["2026-11-08"]] == [1, 2]  # EPL만 요약
    assert "test-key" not in json.dumps(result)


def test_already_stored_fixtures_are_not_fetched_again(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1": envelope(fixture(1))}}, datetime(2026, 11, 8, tzinfo=timezone.utc))
    api = FakeApi(by_date={"2026-11-08": envelope(fixture(1), fixture(5))}, by_id={5: envelope(fixture(5))})
    result, _ = run(api, store, {"dates": ["2026-11-08"]})
    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == ["/fixtures?date=2026-11-08", "/fixtures?id=5"]
    assert result["saved"] == [5] and result["skipped"] == {"alreadyStored": [1]}


def test_fixture_ids_limit_and_unfinished(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_id={7: envelope(fixture(7, "2H")), 8: envelope(fixture(8)), 9: envelope(fixture(9))})
    result, _ = run(api, store, {"fixtureIds": [7, 8, 9], "limit": 2})
    assert result["calls"] == 2
    assert result["saved"] == [8]
    assert result["skipped"] == {"notFinished": [7], "overLimit": [9]}


def test_nothing_finished_saves_nothing(key, tmp_path):
    # 백필이 켜져 있으면 새 경기 ID가 있는 날짜 조회는 남긴다 (test_backfill.py). 여기서는 날짜 조회 경로만 본다
    store = storage.LocalStorage(tmp_path)
    result, _ = run(FakeApi(by_date={"2026-11-09": envelope(fixture(2, "NS"))}), store,
                    {"dates": ["2026-11-09"], "backfillDays": 0})
    assert result["key"] is None and storage.keys_of(store, af.SOURCE) == []


def test_api_errors_in_date_query_fail_that_date_without_raising(key, tmp_path):
    api = FakeApi(by_date={"2026-11-08": envelope(errors={"plan": "Free plans do not have access to this date"})})
    result, _ = run(api, storage.LocalStorage(tmp_path), {"dates": ["2026-11-08"]})
    assert result["status"] == "failed" and result["stoppedBy"] is None  # plan은 그 요청만의 오류
    assert [f["date"] for f in result["failedDates"]] == ["2026-11-08"] and "plan" in result["failedDates"][0]["error"]


def test_refuses_before_calling_if_this_minute_is_already_saved(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    storage.save_raw(store, af.SOURCE, {"fixtures": {}}, NOW)
    api = FakeApi()
    with pytest.raises(storage.StorageError):
        run(api, store)
    assert api.calls == []


@pytest.mark.parametrize("value", ["false", "False", 0, 1, None])
def test_refetch_must_be_a_boolean(key, tmp_path, value):
    api = FakeApi()
    with pytest.raises(ValueError, match="refetch"):
        run(api, storage.LocalStorage(tmp_path), {"fixtureIds": [1], "refetch": value})
    assert api.calls == []


def test_missing_key_fails_before_any_call(monkeypatch, tmp_path):
    monkeypatch.delenv("APIFOOTBALL_KEY", raising=False)
    api = FakeApi()
    with pytest.raises(ConfigError, match="APIFOOTBALL_KEY"):
        run(api, storage.LocalStorage(tmp_path))
    assert api.calls == []


@pytest.mark.parametrize("event", [{"limit": 0}, {"limit": 500}, {"fixtureIds": []}, {"fixtureIds": ["1"]},
                                   {"dates": ["11/08/2026"]}, {"dates": ["2026-11-08"], "fixtureIds": [1]}])
def test_bad_events(event):
    with pytest.raises(ValueError):
        collector.parse_event(event, NOW.date())


def test_second_run_in_the_same_minute_stops_before_calling(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    store.put(storage.reservation_key(storage.raw_key(af.SOURCE, NOW)), b"")  # 다른 실행이 이 분을 잡고 있다
    api = FakeApi()
    with pytest.raises(storage.StorageError, match="another run"):
        run(api, store)
    assert api.calls == []


def test_failed_run_leaves_no_reservation_and_no_raw(key, tmp_path):
    # 호출 오류가 아닌 예외(코드 버그 등)는 그대로 나가고, 자리 표시는 지워진다
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_date={"2026-11-08": RuntimeError("bug")})
    with pytest.raises(RuntimeError):
        run(api, store, {"dates": ["2026-11-08"]})
    assert list(tmp_path.rglob("*.lock")) == [] and storage.keys_of(store, af.SOURCE) == []


def test_remaining_daily_calls_from_headers_cap_the_run(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_date={"2026-11-08": envelope(fixture(1), fixture(2), fixture(3))},
                  by_id={i: envelope(fixture(i)) for i in (1, 2, 3)}, day_remaining=2)
    result, _ = run(api, store, {"dates": ["2026-11-08"]})
    # 날짜 조회 뒤 남은 2회만 쓴다 (limit 15보다 적다)
    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == [
        "/fixtures?date=2026-11-08", "/fixtures?id=1", "/fixtures?id=2"]
    assert result["saved"] == [1, 2] and result["skipped"] == {"overQuota": [3]}
    assert result["quota"] == {"dayLimit": 100, "dayRemaining": 0, "minuteLimit": 10, "minuteRemaining": 9}


def test_quota_is_unknown_without_headers(key, tmp_path):
    result, _ = run(FakeApi(by_id={8: envelope(fixture(8))}), storage.LocalStorage(tmp_path), {"fixtureIds": [8]})
    assert result["quota"] == {"dayLimit": None, "dayRemaining": None, "minuteLimit": None, "minuteRemaining": None}


def test_errors_after_some_fixtures_keep_what_was_fetched(key, tmp_path):
    from common import http

    store = storage.LocalStorage(tmp_path)
    bad_shape = {"errors": [], "response": [{"league": {"id": 39}}]}  # fixture 필드가 없다
    api = FakeApi(by_date={"2026-11-08": envelope(*(fixture(i) for i in (1, 2, 3, 4, 5, 6)))},
                  by_id={1: envelope(fixture(1)), 2: http.HttpError("u", 503, "busy"),
                         3: http.NetworkError("timed out"), 4: envelope(errors={"plan": "not in your plan"}),
                         5: bad_shape, 6: envelope(fixture(6))})
    result, _ = run(api, store, {"dates": ["2026-11-08"]})

    assert result["status"] == "failed" and result["stoppedBy"] is None
    assert result["saved"] == [1, 6] and result["calls"] == 7
    assert [f["id"] for f in result["failed"]] == [2, 3, 4, 5]
    assert "HTTP 503" in result["failed"][0]["error"] and "plan" in result["failed"][2]["error"]
    assert "unexpected response shape" in result["failed"][3]["error"]
    assert sorted(storage.load_raw(store, result["key"])["fixtures"]) == ["1", "6"]
    assert list(tmp_path.rglob("*.lock")) == []


@pytest.mark.parametrize("error", [envelope(errors={"requests": "You have reached the request limit for the day"}),
                                   envelope(errors={"token": "Error/Missing application key"}),
                                   "http429", "http401"])
def test_error_that_repeats_stops_the_remaining_calls(key, tmp_path, error):
    from common import http

    if error == "http429":
        error = http.HttpError("u", 429, "Too Many Requests")
    elif error == "http401":
        error = http.HttpError("u", 401, "Unauthorized")
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_id={1: envelope(fixture(1)), 2: error, 3: envelope(fixture(3))})
    result, _ = run(api, store, {"fixtureIds": [1, 2, 3]})

    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == ["/fixtures?id=1", "/fixtures?id=2"]
    assert result["status"] == "failed" and result["stoppedBy"].startswith("fixture 2")
    assert result["saved"] == [1] and result["skipped"] == {"afterStop": [3]}
    assert [f["id"] for f in result["failed"]] == [2]


def test_successful_run_has_success_status(key, tmp_path):
    result, _ = run(FakeApi(by_id={8: envelope(fixture(8))}), storage.LocalStorage(tmp_path), {"fixtureIds": [8]})
    assert (result["status"], result["failed"], result["stoppedBy"]) == ("success", [], None)


@pytest.mark.parametrize("bad", [
    "http", "shape",
])
def test_date_query_failure_keeps_the_other_date_and_does_not_raise(key, tmp_path, bad):
    from common import http

    store = storage.LocalStorage(tmp_path)
    failing = http.HttpError("u", 500, "down") if bad == "http" else {"errors": [], "response": [{"fixture": {}}]}
    api = FakeApi(by_date={"2026-11-08": failing, "2026-11-09": envelope(fixture(1))},
                  by_id={1: envelope(fixture(1))})
    result, _ = run(api, store)
    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == [
        "/fixtures?date=2026-11-08", "/fixtures?date=2026-11-09", "/fixtures?id=1"]
    assert result["status"] == "failed" and result["saved"] == [1]
    assert [f["date"] for f in result["failedDates"]] == ["2026-11-08"]
    assert storage.load_raw(store, result["key"])["dateQueries"] == {"2026-11-09": [collector.summarize(fixture(1))]}


def test_incomplete_fixture_is_saved_marked_and_refetched_up_to_the_limit(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_id={1: envelope(fixture(1, stats_teams=(42,))), 2: envelope(fixture(2, starters=10))})
    first, _ = run(api, store, {"fixtureIds": [1, 2]})
    # 모자란 응답도 원본에 넣고 빠진 것을 표시한다
    assert first["saved"] == [1, 2] and first["incomplete"] == {1: ["statistics"], 2: ["lineups"]}
    assert storage.load_raw(store, first["key"])["incomplete"] == {"1": ["statistics"], "2": ["lineups"]}
    assert first["status"] == "success"

    def again(minutes):
        api.calls.clear()
        result, _ = run(api, store, {"fixtureIds": [1, 2]}, now=NOW + timedelta(minutes=minutes))
        return [u.removeprefix(af.BASE_URL) for u, _ in api.calls], result

    calls, result = again(30)  # 1시간이 안 됐으면 기다린다
    assert calls == [] and result["skipped"] == {"incompleteWaiting": [1, 2]}
    api.by_id[2] = envelope(fixture(2))  # 2는 다 왔다
    calls, result = again(61)
    assert calls == ["/fixtures?id=1", "/fixtures?id=2"] and result["incomplete"] == {1: ["statistics"]}
    calls, result = again(122)  # 1은 세 번째, 2는 이미 다 왔다
    assert calls == ["/fixtures?id=1"] and result["skipped"] == {"alreadyStored": [2]}
    calls, result = again(183)  # 1은 세 번 받아도 모자라 멈춘다
    assert calls == [] and result["skipped"] == {"incompleteGaveUp": [1], "alreadyStored": [2]}
    api.calls.clear()
    run(api, store, {"fixtureIds": [1], "refetch": True}, now=NOW + timedelta(minutes=185))
    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == ["/fixtures?id=1"]  # 수동 refetch는 받는다


def test_old_bundle_without_marker_is_judged_by_its_content(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    old_at = datetime(2026, 11, 8, 20, 0, tzinfo=timezone.utc)
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1": envelope(fixture(1)),
                                                     "2": envelope(fixture(2, stats_teams=()))}}, old_at)
    api = FakeApi(by_id={2: envelope(fixture(2))})
    result, _ = run(api, store, {"fixtureIds": [1, 2]})
    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == ["/fixtures?id=2"]
    assert result["skipped"] == {"alreadyStored": [1]} and result["incomplete"] == {}


def test_lambda_time_left_stops_calls_and_saves_what_was_fetched(key, tmp_path):
    # 호출마다 40초가 걸린다고 보면 135초에서 1번(75초 필요), 95초에서 2번(81.5초 필요), 55초에서는 못 부른다
    store = storage.LocalStorage(tmp_path)
    context = LambdaContext(135)
    api = FakeApi(by_id={i: envelope(fixture(i)) for i in (1, 2, 3, 4)})
    result = collector.handler({"fixtureIds": [1, 2, 3, 4]}, context, fetch=context.timed(api, 40),
                               sleep=lambda s: None, store=store, now=NOW)
    assert len(api.calls) == 2 and result["saved"] == [1, 2]
    assert result["skipped"] == {"overTime": [3, 4]} and result["status"] == "failed"
    assert set(storage.load_raw(store, result["key"])["fixtures"]) == {"1", "2"}


def test_date_queries_skipped_for_lack_of_calls_are_reported(key, tmp_path):
    # 날짜 조회를 건너뛴 이유만 본다(백필을 켜면 football-data 원본이 없어 failed가 된다, test_backfill.py)
    store = storage.LocalStorage(tmp_path)
    result, _ = run(FakeApi(), store, {"limit": 1, "backfillDays": 0})
    assert result["skipped"] == {"dateQueryOverLimit": ["2026-11-09"]} and result["status"] == "success"
    result, _ = run(FakeApi(day_remaining=0), store, now=NOW + timedelta(minutes=1))  # 첫 응답: 남은 호출 0
    assert result["skipped"] == {"dateQueryOverQuota": ["2026-11-09"]}
    api = FakeApi(by_date={"2026-11-08": envelope(errors={"token": "Missing application key"})})
    result, _ = run(api, store, now=NOW + timedelta(minutes=2))
    assert result["skipped"] == {"dateQueryAfterStop": ["2026-11-09"]} and len(api.calls) == 1
    context = LambdaContext(80)  # 첫 날짜 조회 75초, 두 번째 81.5초가 필요하다
    result = collector.handler({}, context, fetch=context.timed(FakeApi(), 10), sleep=lambda s: None, store=store,
                               now=NOW + timedelta(minutes=3))
    assert result["skipped"] == {"dateQueryOverTime": ["2026-11-09"]} and result["status"] == "failed"


def test_fetched_at_is_the_time_of_each_fixture_call(key, tmp_path):
    # 실행이 10:00에 시작해도 경기마다 받은 시각을 남긴다. 늦게 받은 경기는 1시간 간격도 그 시각부터 센다
    store = storage.LocalStorage(tmp_path)
    times = iter([NOW + timedelta(minutes=m) for m in (0, 2, 9)])  # 실행 시작, 경기 1, 경기 2
    api = FakeApi(by_id={1: envelope(fixture(1, stats_teams=())), 2: envelope(fixture(2, stats_teams=()))})
    result = collector.handler({"fixtureIds": [1, 2]}, None, fetch=api, sleep=lambda s: None, store=store,
                               clock=lambda: next(times))
    bundle = storage.load_raw(store, result["key"])
    assert result["key"].endswith("/0030.json")
    assert bundle["fetchedAt"] == {"1": (NOW + timedelta(minutes=2)).isoformat(),
                                   "2": (NOW + timedelta(minutes=9)).isoformat()}
    api.calls.clear()
    result, _ = run(api, store, {"fixtureIds": [1, 2]}, now=NOW + timedelta(minutes=65))
    assert [u.removeprefix(af.BASE_URL) for u, _ in api.calls] == ["/fixtures?id=1"]  # 2는 아직 56분
    assert result["skipped"] == {"incompleteWaiting": [2]}


# 원본 묶음의 run (실행 결과)

def test_bundle_keeps_the_run_result(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_id={1: envelope(fixture(1)), 2: envelope(errors={"bug": "x"})})
    result, _ = run(api, store, {"fixtureIds": [1, 2, 3], "limit": 2})
    run_info = storage.load_raw(store, result["key"])["run"]
    assert run_info["collector"] == "collect-match-stats" and run_info["status"] == "failed"
    assert run_info["calls"] == 2 and [f["id"] for f in run_info["failed"]] == [2]
    assert run_info["skipped"] == {"overLimit": [3]} and run_info["stoppedBy"] is None
    assert set(run_info) == {"collector", "status", "calls", "quota", "failed", "failedDates", "stoppedBy", "skipped"}
    ok, _ = run(FakeApi(by_id={5: envelope(fixture(5))}), store, {"fixtureIds": [5]}, now=NOW + timedelta(minutes=1))
    assert storage.load_raw(store, ok["key"])["run"]["status"] == "success"


def test_failed_run_with_nothing_fetched_saves_only_the_run(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_date={"2026-11-08": envelope(errors={"token": "Missing application key"})})
    result, _ = run(api, store)
    bundle = storage.load_raw(store, result["key"])
    assert bundle["fixtures"] == {} and bundle["run"]["status"] == "failed"
    assert bundle["run"]["skipped"] == {"dateQueryAfterStop": ["2026-11-09"]} and "token" in bundle["run"]["stoppedBy"]


def test_run_only_bundle_loads_as_nothing(key, tmp_path):
    # 8단계 S3 이벤트로 load-to-rds가 run만 담은 묶음을 받아도 파싱 오류 없이 0행이다
    from load_to_rds import api_football as loader_af

    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_date={"2026-11-08": envelope(errors={"token": "Missing application key"})})
    result, _ = run(api, store)
    rows = loader_af.parse_bundle(loader_af.read_bundle(store, result["key"]))
    assert list(rows) == []


# 경기별 실패도 다시 받기 시도로 센다

def ids_called(api):
    calls = [u.removeprefix(af.BASE_URL) for u, _ in api.calls]
    api.calls.clear()
    return calls


def test_failed_fixture_waits_an_hour_and_stops_after_three_attempts(key, tmp_path):
    from common import http

    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_id={1: http.HttpError("u", 500, "down")})

    def at(minutes):
        result, _ = run(api, store, {"fixtureIds": [1]}, now=NOW + timedelta(minutes=minutes))
        return ids_called(api), result

    calls, result = at(0)
    assert calls == ["/fixtures?id=1"] and result["failed"][0]["at"] == NOW.isoformat()
    assert storage.load_raw(store, result["key"])["fixtures"] == {}  # 받은 것은 없어도 실패 기록은 남는다
    calls, result = at(30)
    assert calls == [] and result["skipped"] == {"incompleteWaiting": [1]}
    assert at(61)[0] == ["/fixtures?id=1"]
    api.by_id[1] = envelope(fixture(1, stats_teams=()))  # 세 번째는 받았지만 모자란다
    calls, result = at(122)
    assert calls == ["/fixtures?id=1"] and result["incomplete"] == {1: ["statistics"]}
    calls, result = at(183)
    assert calls == [] and result["skipped"] == {"incompleteGaveUp": [1]}


def test_unfinished_and_empty_responses_count_as_attempts(key, tmp_path):
    # 끝나지 않은 경기·빈 응답도 원본의 unsaved에 남겨 1시간·3번 규칙으로 센다 (refetch=true면 보지 않는다)
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_id={7: envelope(fixture(7, "2H"))})  # 8은 빈 응답
    result, _ = run(api, store, {"fixtureIds": [7, 8]})
    bundle = storage.load_raw(store, result["key"])
    assert [(u["id"], u["result"]) for u in bundle["unsaved"]] == [(7, "notFinished"), (8, "notFound")]
    assert bundle["unsaved"][0]["status"] == "2H" and result["status"] == "success"
    ids_called(api)
    result, _ = run(api, store, {"fixtureIds": [7, 8]}, now=NOW + timedelta(minutes=30))
    assert ids_called(api) == [] and result["skipped"] == {"incompleteWaiting": [7, 8]}
    run(api, store, {"fixtureIds": [7, 8], "refetch": True}, now=NOW + timedelta(minutes=31))
    assert ids_called(api) == ["/fixtures?id=7", "/fixtures?id=8"]


def test_failure_that_stopped_the_run_is_not_counted_against_the_fixture(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_id={1: envelope(errors={"requests": "limit reached"})})
    result, _ = run(api, store, {"fixtureIds": [1, 2]})
    assert result["failed"][0].get("stoppedRun") is True and result["skipped"] == {"afterStop": [2]}
    ids_called(api)
    api.by_id[1] = envelope(fixture(1))
    result, _ = run(api, store, {"fixtureIds": [1]}, now=NOW + timedelta(minutes=1))
    assert ids_called(api) == ["/fixtures?id=1"] and result["saved"] == [1]  # 1시간을 기다리지 않는다


def test_attempts_from_old_and_new_bundles_are_counted_together(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    old = datetime(2026, 11, 8, 20, 0, tzinfo=timezone.utc)
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1": envelope(fixture(1, stats_teams=()))}}, old)
    storage.save_raw(store, af.SOURCE, {"fixtures": {}, "run": {"failed": [
        {"id": 1, "error": "HTTP 500", "at": "2026-11-08T21:00:00"},  # 시간대 없는 시각은 UTC로 본다
        {"id": 1, "error": "token", "at": "2026-11-08T21:30:00+00:00", "stoppedRun": True},
        {"error": "no id"}]}}, old + timedelta(hours=1, minutes=1))
    records = af.stored_fixtures(store)
    assert records == {1: af.StoredFixture(False, 2, datetime(2026, 11, 8, 21, 0, tzinfo=timezone.utc), saved=True,
                                           results=frozenset({af.SAVED, af.FAILED}),
                                           kickoff=datetime(2026, 11, 8, 14, 0, tzinfo=timezone.utc),
                                           attempts_at=(old, datetime(2026, 11, 8, 21, 0, tzinfo=timezone.utc)))}


def test_records_keep_kickoff_and_the_last_complete_fetch():
    # 킥오프 24시간 뒤 다시 받기(팀원 요청 11-25)가 쓰는 기록: 킥오프, 다 온 응답의 마지막 시각, 모든 시도 시각
    at = datetime(2026, 11, 8, 17, 0, tzinfo=timezone.utc)
    bundles = [
        (storage.raw_key(af.SOURCE, at), {"fixtures": {"1": envelope(fixture(1))}}),
        (storage.raw_key(af.SOURCE, at + timedelta(hours=2)), {
            "fixtures": {"1": envelope(fixture(1, stats_teams=()))},  # 나중의 모자란 응답은 '마지막 다 온 시각'을 바꾸지 않는다
            "unsaved": [{"id": 2, "result": af.NOT_FINISHED, "at": "2026-11-08T19:00:00+00:00",
                         "kickoff": "2026-11-08T20:00:00+00:00"}]}),
    ]
    records = af.records_of(bundles)
    assert records[1].kickoff == datetime(2026, 11, 8, 14, 0, tzinfo=timezone.utc)
    assert records[1].last_complete_at == at and records[1].complete
    assert records[1].attempts_at == (at, at + timedelta(hours=2))
    assert records[2].kickoff == datetime(2026, 11, 8, 20, 0, tzinfo=timezone.utc)
    assert records[2].last_complete_at is None and records[2].attempts_at == (at + timedelta(hours=2),)


def test_last_attempt_is_the_latest_time_even_if_an_older_bundle_has_it(key, tmp_path):
    # 키(저장 시각) 순서와 fetchedAt 순서가 다를 수 있다: 20:00 묶음에 22:00에 받은 경기(수동 가져오기의 파일 시각 등),
    # 21:00 묶음에 21:00에 받은 경기. 마지막 시도는 나중 묶음의 21:00이 아니라 22:00이다
    store = storage.LocalStorage(tmp_path)
    incomplete = envelope(fixture(1, stats_teams=()))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1": incomplete}, "fetchedAt": {"1": "2026-11-08T22:00:00+00:00"}},
                     datetime(2026, 11, 8, 20, 0, tzinfo=timezone.utc))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1": incomplete}, "fetchedAt": {"1": "2026-11-08T21:00:00+00:00"}},
                     datetime(2026, 11, 8, 21, 0, tzinfo=timezone.utc))
    assert af.stored_fixtures(store)[1].last_at == datetime(2026, 11, 8, 22, 0, tzinfo=timezone.utc)
    api = FakeApi(by_id={1: envelope(fixture(1))})
    result, _ = run(api, store, {"fixtureIds": [1]}, now=datetime(2026, 11, 8, 22, 30, tzinfo=timezone.utc))
    assert api.calls == [] and result["skipped"] == {"incompleteWaiting": [1]}


# 저장된 원본 읽기 범위 (S3 전체를 매번 읽지 않게)

class RecordingStorage(storage.LocalStorage):
    """읽은 원본 키와 목록을 조회한 접두사를 남긴다."""

    def __init__(self, root):
        super().__init__(root)
        self.read, self.listed = [], []

    def get(self, key):
        self.read.append(key)
        return super().get(key)

    def keys(self, prefix):
        self.listed.append(prefix)
        return super().keys(prefix)


def test_default_run_reads_only_recent_date_folders(key, tmp_path):
    store = RecordingStorage(tmp_path)
    edge = NOW - timedelta(days=collector.STORED_DAYS_BACK)       # 가장 오래된 읽는 날짜(11-01)
    old = NOW - timedelta(days=collector.STORED_DAYS_BACK + 1)    # 그 전날(10-31)은 읽지 않는다
    edge_key = storage.save_raw(store, af.SOURCE, {"fixtures": {"2": envelope(fixture(2))}}, edge)
    old_key = storage.save_raw(store, af.SOURCE, {"fixtures": {"1": envelope(fixture(1))}}, old)
    store.read.clear()
    api = FakeApi(by_date={"2026-11-08": envelope(fixture(2))})
    result, _ = run(api, store)
    assert edge_key in store.read and old_key not in store.read
    assert f"raw/{af.SOURCE}/" not in store.listed  # 전체 목록을 보지 않는다
    assert result["skipped"] == {"alreadyStored": [2]}


def test_fixture_ids_read_every_stored_bundle(key, tmp_path):
    # 수동 재수집은 옛 경기일 수 있어 전체를 읽는다
    store = storage.LocalStorage(tmp_path)
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1": envelope(fixture(1))}},
                     datetime(2026, 9, 1, tzinfo=timezone.utc))
    api = FakeApi()
    result, _ = run(api, store, {"fixtureIds": [1]})
    assert api.calls == [] and result["skipped"] == {"alreadyStored": [1]}


# 킥오프 24시간 뒤 다시 받기 (팀원 요청 11-25: API-Football이 xG를 나중에 고치는 경우)

KICKOFF = datetime(2026, 11, 8, 14, 0, tzinfo=timezone.utc)  # fixture()의 킥오프
LATE_NOW = KICKOFF + timedelta(hours=25)  # 11-09 15:00: 날짜 조회(11-08·11-09)가 그 경기를 아직 잡는다


def stored_complete(store, fid=1, hours_after_kickoff=3):
    at = KICKOFF + timedelta(hours=hours_after_kickoff)
    storage.save_raw(store, af.SOURCE, {"fixtures": {str(fid): envelope(fixture(fid))},
                                        "fetchedAt": {str(fid): at.isoformat()}}, at)


def test_match_stored_within_6h_is_fetched_again_after_new_matches(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_date={"2026-11-08": envelope(fixture(1), fixture(5))},
                  by_id={1: envelope(fixture(1)), 5: envelope(fixture(5))})
    result, _ = run(api, store, {"backfillDays": 0}, now=LATE_NOW)
    # 처음 받는 경기(5)를 먼저, 다시 받기(1)는 뒤에
    assert ids_called(api) == ["/fixtures?date=2026-11-08", "/fixtures?date=2026-11-09",
                               "/fixtures?id=5", "/fixtures?id=1"]
    assert result["saved"] == [1, 5] and result["refetchedLate"] == [1] and result["status"] == "success"
    bundle = storage.load_raw(store, result["key"])
    assert bundle["refetchedLate"] == [1] and bundle["fetchedAt"]["1"] == LATE_NOW.isoformat()
    result, _ = run(api, store, {"backfillDays": 0}, now=LATE_NOW + timedelta(hours=2))
    assert ids_called(api) == ["/fixtures?date=2026-11-08", "/fixtures?date=2026-11-09"]
    assert result["skipped"] == {"alreadyStored": [1, 5]}


def test_late_refetch_waits_for_new_matches_within_the_limit(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_date={"2026-11-08": envelope(fixture(1), fixture(5))}, by_id={5: envelope(fixture(5))})
    result, _ = run(api, store, {"limit": 3, "backfillDays": 0}, now=LATE_NOW)
    assert ids_called(api)[-1] == "/fixtures?id=5"
    assert result["skipped"] == {"overLimit": [1]} and result["status"] == "success"


def test_incomplete_late_response_is_not_saved_and_tried_once_more(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_id={1: envelope(fixture(1, stats_teams=(42,)))})
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW)
    assert ids_called(api) == ["/fixtures?id=1"]
    assert result["saved"] == [] and result["skipped"] == {"lateIncomplete": [1]} and result["refetchedLate"] == []
    bundle = storage.load_raw(store, result["key"])
    assert bundle["fixtures"] == {} and [u["result"] for u in bundle["unsaved"]] == [af.LATE_INCOMPLETE]
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(minutes=59))
    assert ids_called(api) == [] and result["skipped"] == {"alreadyStored": [1]}
    run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(hours=1))
    assert ids_called(api) == ["/fixtures?id=1"]  # 두 번째 늦은 시도
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(hours=3))
    assert ids_called(api) == [] and result["skipped"] == {"alreadyStored": [1]}  # 2번이면 먼저 받은 통계로 둔다


def stored_complete_with_xg(store, fid=1, hours_after_kickoff=3):
    at = KICKOFF + timedelta(hours=hours_after_kickoff)
    storage.save_raw(store, af.SOURCE, {"fixtures": {str(fid): envelope(with_xg(fixture(fid)))},
                                        "fetchedAt": {str(fid): at.isoformat()}}, at)


@pytest.mark.parametrize("late_response", [
    lambda: fixture(1),                       # 통계는 있고 xG만 빠짐 (예전에는 '다 온 응답'이라 xG를 지웠다)
    lambda: with_xg(fixture(1), away=None),   # 한 팀 xG가 null
])
def test_late_response_without_the_xg_we_had_is_not_saved(key, tmp_path, late_response):
    # 7-1 리뷰 L1
    store = storage.LocalStorage(tmp_path)
    stored_complete_with_xg(store)
    api = FakeApi(by_id={1: envelope(late_response())})
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW)
    assert ids_called(api) == ["/fixtures?id=1"] and result["status"] == "success"
    assert result["saved"] == [] and result["skipped"] == {"lateNoXg": [1]} and result["refetchedLate"] == []
    bundle = storage.load_raw(store, result["key"])
    assert bundle["fixtures"] == {} and [u["result"] for u in bundle["unsaved"]] == [af.LATE_NO_XG]
    # 늦은 시도로 센다: 1시간 안에는 다시 부르지 않고, 1시간 뒤 한 번 더, xG가 오면 저장
    ids_called(api)
    run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(minutes=30))
    assert ids_called(api) == []
    api.by_id[1] = envelope(with_xg(fixture(1), home="1.31"))
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(hours=1))
    assert result["refetchedLate"] == [1] and result["saved"] == [1]


def test_two_late_responses_without_xg_leave_the_earlier_stats(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    stored_complete_with_xg(store)
    api = FakeApi(by_id={1: envelope(fixture(1))})
    for hours in (0, 1):
        run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(hours=hours))
    ids_called(api)
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(hours=3))
    assert ids_called(api) == [] and result["skipped"] == {"alreadyStored": [1]}  # 늦은 시도 2번이면 그만


def test_late_response_with_xg_replaces_the_earlier_xg(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    stored_complete_with_xg(store)
    api = FakeApi(by_id={1: envelope(with_xg(fixture(1), home="1.45"))})
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW)
    assert result["refetchedLate"] == [1] and result["saved"] == [1]


def test_late_response_without_xg_is_saved_when_we_never_had_xg(key, tmp_path):
    # 처음부터 xG가 없던 경기(저장된 응답에 xG 없음)는 지금처럼 저장한다
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_id={1: envelope(fixture(1))})
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW)
    assert result["refetchedLate"] == [1] and result["saved"] == [1]


def test_failed_late_call_is_partial_and_counts_as_a_late_attempt(key, tmp_path, caplog):
    # 이미 완전한 통계가 있으므로 늦은 재수집 실패만으로는 failed(알람)가 아니라 partial(WARNING)이다 (11-25 결정)
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_id={1: http.HttpError("u", 500, "down")})
    with caplog.at_level("WARNING"):
        result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW)
    assert result["status"] == "partial" and [f["id"] for f in result["failed"]] == [1]
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    assert any("late re-fetch failed: [1]" in r.getMessage() for r in caplog.records if r.levelname == "WARNING")
    bundle = storage.load_raw(store, result["key"])  # 실행을 남겨야 늦은 시도로 센다
    assert bundle["run"]["status"] == "partial"
    assert bundle["run"]["problem"] == "late re-fetch failed: [1] (complete stats already stored)"
    ids_called(api)
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(minutes=30))
    assert ids_called(api) == [] and result["status"] == "success"  # 1시간 간격
    api.by_id[1] = envelope(fixture(1))
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW + timedelta(hours=1))
    assert ids_called(api) == ["/fixtures?id=1"] and result["refetchedLate"] == [1] and result["status"] == "success"


def test_late_failure_with_another_failed_call_is_still_failed(key, tmp_path, caplog):
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_date={"2026-11-08": envelope(fixture(1), fixture(5))},
                  by_id={1: http.HttpError("u", 500, "down"), 5: http.HttpError("u", 503, "busy")})
    with caplog.at_level("ERROR"):
        result, _ = run(api, store, {"backfillDays": 0}, now=LATE_NOW)
    assert result["status"] == "failed" and sorted(f["id"] for f in result["failed"]) == [1, 5]
    assert [r for r in caplog.records if r.levelname == "ERROR"]
    assert "problem" not in storage.load_raw(store, result["key"])["run"]


def test_late_call_that_stops_the_run_is_failed(key, tmp_path):
    # 하루 한도·키 오류처럼 남은 호출을 멈추는 실패는 그 경기 탓이 아니라 실행 실패다
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_id={1: envelope(errors={"requests": "limit reached"})})
    result, _ = run(api, store, {"fixtureIds": [1]}, now=LATE_NOW)
    assert result["status"] == "failed" and result["stoppedBy"]


def test_late_failure_with_a_date_query_failure_is_failed(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_date={"2026-11-08": envelope(fixture(1)), "2026-11-09": http.HttpError("u", 500, "down")},
                  by_id={1: http.HttpError("u", 500, "down")})
    result, _ = run(api, store, {"backfillDays": 0}, now=LATE_NOW)
    assert result["status"] == "failed" and len(result["failedDates"]) == 1


def record(last_complete_hours=3, late_hours=(), complete=True):
    """킥오프 기준 시각(시간)으로 만든 시도 기록."""
    first = KICKOFF + timedelta(hours=last_complete_hours)
    late = tuple(KICKOFF + timedelta(hours=h) for h in late_hours)
    return af.StoredFixture(complete, 1 + len(late), max((first,) + late), saved=True, kickoff=KICKOFF,
                            last_complete_at=first if complete else None, attempts_at=(first,) + late)


@pytest.mark.parametrize("rec, hours, due", [
    (record(), 24, True),                                      # 킥오프 24시간 정각부터
    (record(), 24 - 1 / 60, False),                            # 1분 전
    (record(), 24 * 7, True),                                  # 7일 정각까지
    (record(), 24 * 7 + 1 / 60, False),                        # 앞으로 경기와 최근 7일만
    (record(last_complete_hours=6 - 1 / 60), 30, True),        # 킥오프 6시간 안에 받음
    (record(last_complete_hours=6), 30, False),                # 6시간 정각에 받은 것은 '안'이 아니다
    (record(complete=False), 30, False),                       # 다 온 응답이 없으면 원래 다시 받기 규칙을 따른다
    (record(late_hours=(25,)), 25.5, False),                   # 늦은 시도 뒤 1시간 전
    (record(late_hours=(25,)), 26, True),                      # 1시간 뒤 한 번 더
    (record(late_hours=(25, 26)), 30, False),                  # 늦은 시도 2번이면 그만
])
def test_late_refetch_due_boundaries(rec, hours, due):
    assert collector.late_refetch_due(rec, KICKOFF + timedelta(hours=hours)) is due


def with_xg(f, home="1.20", away="0.85"):
    """fixture()에 두 팀 xG를 넣는다 (값 None·""이면 그 팀은 xG 없음)."""
    for stats, value in zip(f["statistics"], (home, away)):
        stats["statistics"].append({"type": "expected_goals", "value": value})
    return f


@pytest.mark.parametrize("make, expected", [
    (lambda: with_xg(fixture(1)), True),
    (lambda: fixture(1), False),
    (lambda: with_xg(fixture(1), away=None), False),
    (lambda: with_xg(fixture(1), home=""), False),
    (lambda: with_xg(fixture(1, stats_teams=(42,))), False),        # 한 팀 통계만
    (lambda: {"teams": "x"}, False),
])
def test_has_xg(make, expected):
    assert af.has_xg(make()) is expected


def test_records_remember_whether_the_last_complete_response_had_xg():
    early, late, later = (KICKOFF + timedelta(hours=h) for h in (3, 26, 27))

    def bundle(f, at):
        return (storage.raw_key(af.SOURCE, at), {"fixtures": {"1": envelope(f)}, "fetchedAt": {"1": at.isoformat()}})
    assert af.records_of([bundle(with_xg(fixture(1)), early)])[1].last_complete_has_xg is True
    assert af.records_of([bundle(fixture(1), early)])[1].last_complete_has_xg is False
    # 나중의 다 온 응답이 정한다. 모자란 응답은 바꾸지 않는다
    records = af.records_of([bundle(with_xg(fixture(1)), early), bundle(fixture(1), late)])
    assert records[1].last_complete_has_xg is False
    records = af.records_of([bundle(with_xg(fixture(1)), early), bundle(fixture(1, starters=5), late)])
    assert records[1].last_complete_has_xg is True and records[1].last_complete_at == early
    records = af.records_of([bundle(fixture(1), early), bundle(with_xg(fixture(1)), later), bundle(fixture(1), late)])
    assert records[1].last_complete_has_xg is True  # 시각으로 본다 (묶음 순서가 아니라)


def test_late_refetch_due_needs_a_kickoff():
    rec = af.StoredFixture(True, 1, KICKOFF, saved=True, last_complete_at=KICKOFF, attempts_at=(KICKOFF,))
    assert collector.late_refetch_due(rec, KICKOFF + timedelta(days=2)) is False
    assert collector.late_refetch_due(None, KICKOFF + timedelta(days=2)) is False


def test_manual_refetch_is_unchanged_by_the_late_rule(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    stored_complete(store)
    api = FakeApi(by_id={1: envelope(fixture(1, stats_teams=(42,)))})
    result, _ = run(api, store, {"fixtureIds": [1], "refetch": True}, now=LATE_NOW)
    # refetch=true는 지금처럼 무엇이든 저장한다 (늦은 다시 받기의 '모자라면 저장 안 함'은 자동 실행에만)
    assert result["saved"] == [1] and result["refetchedLate"] == [] and result["incomplete"] == {1: ["statistics"]}
