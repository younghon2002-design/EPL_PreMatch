"""collect_match_stats (가짜 API, DB 없음)."""

import json
from datetime import datetime, timezone

import pytest

from collect_match_stats import handler as collector
from common import api_football as af
from common import storage
from common.config import ConfigError

NOW = datetime(2026, 11, 9, 0, 30, tzinfo=timezone.utc)


def fixture(fid, status="FT", league=39, home=42, away=1346):
    return {"fixture": {"id": fid, "date": "2026-11-08T14:00:00+00:00", "status": {"short": status}},
            "league": {"id": league, "season": 2026}, "teams": {"home": {"id": home}, "away": {"id": away}},
            "lineups": [], "statistics": []}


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
    store = storage.LocalStorage(tmp_path)
    result, _ = run(FakeApi(by_date={"2026-11-09": envelope(fixture(2, "NS"))}), store, {"dates": ["2026-11-09"]})
    assert result["key"] is None and storage.keys_of(store, af.SOURCE) == []


def test_api_errors_in_body_stop_the_run(key, tmp_path):
    api = FakeApi(by_date={"2026-11-08": envelope(errors={"plan": "Free plans do not have access to this date"})})
    with pytest.raises(af.ApiFootballError, match="plan"):
        run(api, storage.LocalStorage(tmp_path), {"dates": ["2026-11-08"]})


def test_refuses_before_calling_if_this_minute_is_already_saved(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    storage.save_raw(store, af.SOURCE, {"fixtures": {}}, NOW)
    api = FakeApi()
    with pytest.raises(storage.StorageError):
        run(api, store)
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
    store = storage.LocalStorage(tmp_path)
    api = FakeApi(by_date={"2026-11-08": envelope(errors={"token": "Missing application key"})})
    with pytest.raises(af.ApiFootballError):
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
