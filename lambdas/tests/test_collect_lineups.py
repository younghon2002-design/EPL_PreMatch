"""collect_lineups (가짜 API, DB 없음). 라인업은 실제 원본(아스널-코번트리)의 startXI를 킥오프 전 응답 모양으로 쓴다.

킥오프 전 경기 ID 응답은 경기 후와 같은 모양이고, 발표 전에는 lineups가 []다(11-09 실제 호출로 확인).
"""

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from collect_lineups import handler as collector
from common import api_football as af
from common import storage
from common.config import ConfigError
from conftest import LambdaContext, fixture_json

NOW = datetime(2026, 11, 21, 14, 0, tzinfo=timezone.utc)
REAL = af.fixture_of(fixture_json("bundle.json", "api-football")["fixtures"]["1557367"])


def fixture(fid, minutes, status="NS", league=39):
    """날짜 조회 응답의 경기 하나 (lineups 없음). minutes = NOW 기준 킥오프까지 분."""
    kickoff = NOW + timedelta(minutes=minutes)
    return {"fixture": {"id": fid, "date": kickoff.isoformat(), "status": {"short": status}},
            "league": {"id": league, "season": 2026}, "teams": {"home": {"id": 42}, "away": {"id": 1346}}}


def by_id(fid, minutes, status="NS", teams=2, starters=11):
    """경기 ID 응답. teams=0이면 발표 전(lineups [])."""
    f = fixture(fid, minutes, status)
    lineups = copy.deepcopy(REAL["lineups"])[:teams]
    for lu in lineups:
        lu["startXI"] = lu["startXI"][:starters]
    return envelope({**f, "events": [], "lineups": lineups, "statistics": [], "players": []})


def envelope(*fixtures):
    return {"get": "fixtures", "parameters": {}, "errors": [], "results": len(fixtures), "response": list(fixtures)}


class FakeApi:
    """(응답, 헤더)를 돌려준다. 응답 자리에 예외를 넣으면 그 호출에서 던진다.
    day_remaining을 주면 첫 응답의 남은 하루 호출 수이고 호출마다 1씩 준다."""

    def __init__(self, by_date=None, ids=None, day_remaining=None):
        self.calls = []
        self.by_date = by_date or {}
        self.ids = ids or {}
        self.day_remaining = day_remaining

    def __call__(self, url, headers):
        path = url.removeprefix(af.BASE_URL)
        self.calls.append(path)
        if path.startswith("/fixtures?date="):
            body = self.by_date.get(path.split("=", 1)[1], envelope())
        else:
            body = self.ids.get(int(path.split("=", 1)[1]), envelope())
        if isinstance(body, Exception):
            raise body
        if self.day_remaining is None:
            return body, {}
        return body, {"x-ratelimit-requests-limit": "100",
                      "x-ratelimit-requests-remaining": str(self.day_remaining - len(self.calls) + 1),
                      "x-ratelimit-limit": "10", "x-ratelimit-remaining": "9"}

    def take(self):
        calls, self.calls = self.calls, []
        return calls


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("APIFOOTBALL_KEY", "test-key")


def run(api, store, event=None, at=NOW):
    sleeps = []
    result = collector.handler(event or {}, None, fetch=api, sleep=sleeps.append, store=store, clock=lambda: at)
    return result, sleeps


def test_window_picks_upcoming_epl_matches_and_saves_only_complete_lineups(store):
    api = FakeApi(by_date={"2026-11-21": envelope(
        fixture(1, 30), fixture(2, 35), fixture(3, 36), fixture(4, -15, "1H"), fixture(5, -5),
        fixture(6, 30, league=140))}, ids={1: by_id(1, 30), 2: by_id(2, 35, teams=0)})
    result, sleeps = run(api, store)

    # 오늘 날짜 조회 1회(창이 자정을 넘지 않아 내일은 안 부름) + 창 안의 EPL 경기 2개 (기본 창 35분: 35분은 안, 36분은 밖)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?id=1", "/fixtures?id=2"]
    assert len(sleeps) == 2 and all(s >= 6 for s in sleeps)
    assert result["saved"] == [1] and result["skipped"] == {"noLineupYet": [2]}
    assert [(c["id"], c["minutesBeforeKickoff"], c["lineup"]) for c in result["checked"]] == [
        (1, 30, "complete"), (2, 35, "empty")]
    bundle = storage.load_raw(store, result["key"])
    assert result["key"] == "raw/api-football-lineups/2026-11-21/1400.json"
    assert list(bundle["fixtures"]) == ["1"] and bundle["fetchedAt"] == {"1": NOW.isoformat()}
    assert [s["id"] for s in bundle["dateQueries"]["2026-11-21"]] == [1, 2, 3, 4, 5]  # EPL만 요약
    assert bundle["dateQueriedAt"] == {"2026-11-21": NOW.isoformat()} and bundle["fixtureUpdates"] == {}
    assert "test-key" not in json.dumps(result) + json.dumps(bundle)


def test_window_across_midnight_also_queries_tomorrow(store):
    late = NOW.replace(hour=23, minute=30)
    api = FakeApi()
    result, _ = run(api, store, at=late)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?date=2026-11-22"]
    assert result["dateQueries"] == {"queried": ["2026-11-21", "2026-11-22"], "reused": []}


def test_recent_date_query_is_reused_until_reuse_hours(store):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 30))}, ids={1: by_id(1, 30, teams=0)})
    first, _ = run(api, store)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?id=1"]
    assert first["key"] is not None  # 라인업은 없지만 새 날짜 조회를 저장한다

    # 10분 뒤: 저장해 둔 날짜 조회를 다시 쓰고, 새로 얻은 것이 없으니 원본을 만들지 않는다
    second, _ = run(api, store, at=NOW + timedelta(minutes=10))
    assert api.take() == ["/fixtures?id=1"]
    assert second["dateQueries"] == {"queried": [], "reused": ["2026-11-21"]} and second["key"] is None
    assert len(storage.keys_of(store, af.LINEUPS_SOURCE)) == 1

    # reuseHours=0이면 매번, 기본 6시간이 지나면 다시 부른다
    run(api, store, {"reuseHours": 0}, at=NOW + timedelta(minutes=20))
    assert api.take()[0] == "/fixtures?date=2026-11-21"
    run(api, store, at=NOW + timedelta(hours=6, minutes=21))
    assert api.take() == ["/fixtures?date=2026-11-21"]  # 경기는 이미 시작 시각이 지나 대상이 아니다


def test_lineup_saved_on_a_later_run_is_not_called_again(store):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 30))}, ids={1: by_id(1, 30, teams=0)})
    run(api, store)
    api.ids[1] = by_id(1, 30)
    result, _ = run(api, store, at=NOW + timedelta(minutes=10))
    assert result["saved"] == [1] and result["checked"][0]["minutesBeforeKickoff"] == 20
    api.take()
    third, _ = run(api, store, at=NOW + timedelta(minutes=20))
    assert api.take() == [] and third["skipped"] == {"alreadyStored": [1]} and third["key"] is None


@pytest.mark.parametrize("teams, starters", [(1, 11), (2, 10)])
def test_one_team_or_short_lineup_is_not_saved(store, teams, starters):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 30))}, ids={1: by_id(1, 30, teams=teams,
                                                                                    starters=starters)})
    result, _ = run(api, store)
    assert result["saved"] == [] and result["skipped"] == {"partialLineup": [1]}
    assert storage.load_raw(store, result["key"])["fixtures"] == {}


def test_postponed_match_is_remembered_without_a_new_date_query(store):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 30), fixture(2, 30))},
                  ids={1: by_id(1, 30, status="PST"), 2: by_id(2, 160, teams=0)})
    result, _ = run(api, store)
    # 1은 연기, 2는 킥오프가 2시간 늦춰짐 → 최신 상태를 남긴다
    assert result["skipped"] == {"notScheduled": [1], "noLineupYet": [2]}
    assert result["fixtureUpdates"] == [1, 2]
    updates = storage.load_raw(store, result["key"])["fixtureUpdates"]
    assert (updates["1"]["status"], updates["2"]["kickoff"]) == ("PST", (NOW + timedelta(minutes=160)).isoformat())
    api.take()

    # 10분 뒤: 날짜 조회는 재사용하지만 두 경기 모두 창 밖이라 아무것도 부르지 않는다
    second, _ = run(api, store, at=NOW + timedelta(minutes=10))
    assert api.take() == [] and second["calls"] == 0
    # 늦춰진 킥오프 35분 안에 들어오면 다시 대상이 된다 (날짜 조회는 아직 6시간 안이라 재사용)
    api.ids[2] = by_id(2, 160)
    third, _ = run(api, store, at=NOW + timedelta(minutes=130))
    assert api.take() == ["/fixtures?id=2"] and third["saved"] == [2]


def test_started_match_is_not_saved_even_with_lineups(store):
    api = FakeApi(ids={7: by_id(7, -20, status="1H")})
    result, _ = run(api, store, {"fixtureIds": [7]})
    assert api.take() == ["/fixtures?id=7"]  # 경기 ID를 주면 날짜 조회 없이 그 경기만
    assert result["saved"] == [] and result["skipped"] == {"started": [7]} and result["key"] is None


def test_fixture_ids_save_complete_lineup_without_date_query(store):
    api = FakeApi(ids={8: by_id(8, 45)})
    result, _ = run(api, store, {"fixtureIds": [8, 8]})
    assert api.take() == ["/fixtures?id=8"] and result["saved"] == [8]
    assert storage.load_raw(store, result["key"])["dateQueries"] == {}


def test_limit_counts_the_date_query_and_leaves_the_rest_for_the_next_run(store):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(3, 20), fixture(1, 10), fixture(2, 10))},
                  ids={i: by_id(i, 10, teams=0) for i in (1, 2, 3)})
    result, _ = run(api, store, {"limit": 3})
    # 킥오프가 이른 순(같으면 ID 순)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?id=1", "/fixtures?id=2"]
    assert result["calls"] == 3 and result["skipped"] == {"noLineupYet": [1, 2], "overLimit": [3]}


def test_nothing_in_window_and_fresh_date_query_makes_no_call(store):
    storage.save_raw(store, af.LINEUPS_SOURCE, {"fixtures": {}, "dateQueries": {"2026-11-21": []},
                                                "dateQueriedAt": {"2026-11-21": (NOW - timedelta(hours=1)).isoformat()}},
                     NOW - timedelta(hours=1))
    api = FakeApi()
    result, _ = run(api, store)
    assert api.calls == [] and result["key"] is None and result["calls"] == 0


def test_refuses_before_calling_if_this_minute_is_already_saved(store):
    storage.save_raw(store, af.LINEUPS_SOURCE, {"fixtures": {}}, NOW)
    api = FakeApi()
    with pytest.raises(storage.StorageError):
        run(api, store)
    assert api.calls == []


def test_missing_key_fails_before_any_call(monkeypatch, store):
    monkeypatch.delenv("APIFOOTBALL_KEY")
    api = FakeApi()
    with pytest.raises(ConfigError, match="APIFOOTBALL_KEY"):
        run(api, store)
    assert api.calls == []


@pytest.mark.parametrize("event", [{"windowMinutes": 0}, {"windowMinutes": 241}, {"reuseHours": -1},
                                   {"reuseHours": 25}, {"limit": 0}, {"limit": 41}, {"limit": True},
                                   {"fixtureIds": []}, {"fixtureIds": ["1"]}, {"windowMinutes": "60"}])
def test_bad_events(event):
    with pytest.raises(ValueError):
        collector.parse_event(event)


def test_second_run_in_the_same_minute_stops_before_calling(store):
    store.put(storage.reservation_key(storage.raw_key(af.LINEUPS_SOURCE, NOW)), b"")
    api = FakeApi()
    with pytest.raises(storage.StorageError, match="another run"):
        run(api, store)
    assert api.calls == []


def test_failed_run_leaves_no_reservation_and_no_raw(store, tmp_path):
    # 호출 오류가 아닌 예외(코드 버그 등)는 그대로 나가고, 자리 표시는 지워진다
    api = FakeApi(by_date={"2026-11-21": RuntimeError("bug")})
    with pytest.raises(RuntimeError):
        run(api, store)
    assert list(tmp_path.rglob("*.lock")) == [] and storage.keys_of(store, af.LINEUPS_SOURCE) == []


def test_in_lambda_without_storage_fails_before_calling(monkeypatch):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "collect-lineups")
    monkeypatch.delenv("STORAGE", raising=False)
    api = FakeApi()
    with pytest.raises(ConfigError, match="STORAGE"):
        collector.handler({}, None, fetch=api, sleep=lambda s: None, clock=lambda: NOW)
    assert api.calls == []


def test_remaining_daily_calls_from_headers_cap_the_run(store):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 10), fixture(2, 20), fixture(3, 30))},
                  ids={i: by_id(i, 10 * i, teams=0) for i in (1, 2, 3)}, day_remaining=1)
    result, _ = run(api, store)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?id=1"]
    assert result["skipped"] == {"noLineupYet": [1], "overQuota": [2, 3]}
    assert result["quota"]["dayRemaining"] == 0 and result["quota"]["dayLimit"] == 100


def test_errors_after_some_fixtures_keep_the_lineups_already_fetched(store):
    from common import http

    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 10), fixture(2, 20), fixture(3, 30))},
                  ids={1: by_id(1, 10), 2: http.HttpError("u", 503, "busy"), 3: by_id(3, 30)})
    result, _ = run(api, store)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?id=1", "/fixtures?id=2", "/fixtures?id=3"]
    assert result["status"] == "failed" and result["saved"] == [1, 3]
    assert [f["id"] for f in result["failed"]] == [2] and result["stoppedBy"] is None
    assert sorted(storage.load_raw(store, result["key"])["fixtures"]) == ["1", "3"]
    # 실패한 경기는 저장되지 않았으니 다음 실행에서 다시 확인한다
    api.ids[2] = by_id(2, 20)
    second, _ = run(api, store, at=NOW + timedelta(minutes=1))
    assert api.take() == ["/fixtures?id=2"] and second["saved"] == [2] and second["status"] == "success"


def test_daily_limit_error_stops_and_keeps_the_date_query(store):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 10), fixture(2, 20))},
                  ids={1: {"errors": {"requests": "limit reached"}, "response": []}, 2: by_id(2, 20)})
    result, _ = run(api, store)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?id=1"]
    assert result["skipped"] == {"afterStop": [2]} and "requests" in result["stoppedBy"]
    assert storage.load_raw(store, result["key"])["dateQueries"]["2026-11-21"]  # 날짜 조회는 남겨 다음에 재사용


def test_malformed_fixture_response_fails_only_that_fixture(store):
    api = FakeApi(ids={7: {"errors": [], "response": [{"fixture": {"id": 7}}]}, 8: by_id(8, 40)})
    result, _ = run(api, store, {"fixtureIds": [7, 8]})
    assert result["saved"] == [8] and result["failed"][0]["id"] == 7
    assert "unexpected response shape" in result["failed"][0]["error"]


def test_lambda_time_left_skips_the_date_query_and_fixtures(store):
    context = LambdaContext(74)  # 첫 호출에도 75초(HTTP 30 + 저장 45)가 필요하다
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 10))}, ids={1: by_id(1, 10)})
    result = collector.handler({}, context, fetch=api, sleep=lambda s: None, store=store, clock=lambda: NOW)
    assert api.take() == [] and result["skipped"] == {"dateQueryOverTime": ["2026-11-21"]}
    assert result["status"] == "failed"
    assert storage.load_raw(store, result["key"])["run"]["skipped"] == {"dateQueryOverTime": ["2026-11-21"]}
    # 첫 경기 75초, 두 번째 81.5초(간격 6.5초)가 필요하다
    result = collector.handler({"fixtureIds": [1, 2]}, LambdaContext(80), fetch=api, sleep=lambda s: None,
                               store=store, clock=lambda: NOW + timedelta(minutes=1))
    assert api.take() == ["/fixtures?id=1"] and result["skipped"] == {"overTime": [2]} and result["saved"] == [1]


def test_date_query_failure_does_not_raise_and_keeps_the_other_day(store):
    from common import http

    late = NOW.replace(hour=23, minute=30)  # 창(35분)이 다음 날로 넘어가 두 날짜를 조회한다
    tomorrow_fixture = {**fixture(1, 0), "fixture": {"id": 1, "date": "2026-11-22T00:00:00+00:00",
                                                     "status": {"short": "NS"}}}
    by_id_1 = envelope({**tomorrow_fixture, "events": [], "lineups": copy.deepcopy(REAL["lineups"]),
                        "statistics": [], "players": []})
    api = FakeApi(by_date={"2026-11-21": http.NetworkError("timed out"), "2026-11-22": envelope(tomorrow_fixture)},
                  ids={1: by_id_1})
    result, _ = run(api, store, at=late)
    assert api.take() == ["/fixtures?date=2026-11-21", "/fixtures?date=2026-11-22", "/fixtures?id=1"]
    assert result["status"] == "failed" and result["saved"] == [1]
    assert [f["date"] for f in result["failedDates"]] == ["2026-11-21"]
    assert result["dateQueries"] == {"queried": ["2026-11-22"], "reused": []}
    bundle = storage.load_raw(store, result["key"])
    assert set(bundle["dateQueries"]) == {"2026-11-22"}  # 실패한 날짜는 저장하지 않아 다음 실행이 다시 조회한다


def test_fatal_date_query_error_stops_without_raising(store):
    api = FakeApi(by_date={"2026-11-21": {"errors": {"requests": "limit reached"}, "response": []}})
    result, _ = run(api, store)
    assert api.take() == ["/fixtures?date=2026-11-21"]
    assert result["status"] == "failed" and "requests" in result["stoppedBy"]
    assert result["failedDates"][0]["date"] == "2026-11-21"


# 원본 묶음의 run (실행 결과)

def test_bundle_keeps_the_run_result(store):
    api = FakeApi(by_date={"2026-11-21": envelope(fixture(1, 10), fixture(2, 20))},
                  ids={1: {"errors": {"bug": "x"}, "response": []}, 2: by_id(2, 20)}, day_remaining=50)
    result, _ = run(api, store)
    run_info = storage.load_raw(store, result["key"])["run"]
    assert run_info == {"collector": "collect-lineups", "status": "failed", "calls": 3, "quota": result["quota"],
                        "failed": result["failed"], "failedDates": [], "stoppedBy": None, "skipped": {}}
    assert run_info["failed"][0]["id"] == 1


def test_failed_run_with_nothing_new_saves_only_the_run(store):
    api = FakeApi(by_date={"2026-11-21": {"errors": {"token": "Missing application key"}, "response": []}})
    result, _ = run(api, store)
    bundle = storage.load_raw(store, result["key"])
    assert (bundle["fixtures"], bundle["dateQueries"], bundle["fixtureUpdates"]) == ({}, {}, {})
    assert bundle["run"]["status"] == "failed" and bundle["run"]["failedDates"][0]["date"] == "2026-11-21"
    # 다음 실행은 이 묶음을 읽고도 그대로 날짜 조회를 다시 한다
    api.by_date["2026-11-21"] = envelope()
    result, _ = run(api, store, at=NOW + timedelta(minutes=10))
    assert "/fixtures?date=2026-11-21" in api.take() and result["status"] == "success"


def test_successful_run_with_nothing_new_saves_nothing(store):
    storage.save_raw(store, af.LINEUPS_SOURCE, {"fixtures": {}, "dateQueries": {"2026-11-21": []},
                                                "dateQueriedAt": {"2026-11-21": NOW.isoformat()}},
                     NOW - timedelta(minutes=10))
    result, _ = run(FakeApi(), store)
    assert result["status"] == "success" and result["key"] is None
