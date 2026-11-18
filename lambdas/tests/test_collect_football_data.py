import json
import logging
from datetime import datetime, timezone

import pytest

from collect_football_data import handler as collector
from common import storage
from common.config import ConfigError
from common.http import HttpError, NetworkError
from conftest import LambdaContext

AT = datetime(2026, 11, 8, 3, 0, tzinfo=timezone.utc)


class FakeApi:

    def __init__(self, fail_on=None, status=403, error=None):
        self.calls = []
        self.fail_on = fail_on
        self.error = error or (lambda url: HttpError(url, status, '{"message": "restricted"}'))

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        if self.fail_on and self.fail_on in url:
            raise self.error(url)
        return {"url": url}


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("FOOTBALL_DATA_TOKEN", "test-token")


def test_fetches_matches_and_standings_once_each_with_gap(token, tmp_path):
    api = FakeApi()
    sleeps = []
    store = storage.LocalStorage(tmp_path)
    result = collector.handler({"season": 2025}, None, fetch=api, sleep=sleeps.append, store=store, now=AT)

    assert [url for url, _ in api.calls] == [
        "https://api.football-data.org/v4/competitions/PL/matches?season=2025",
        "https://api.football-data.org/v4/competitions/PL/standings?season=2025",
    ]
    assert all(headers["X-Auth-Token"] == "test-token" for _, headers in api.calls)
    # 분당 10회 제한: 두 호출 사이 6초 이상
    assert sleeps == [collector.MIN_INTERVAL_SECONDS] and sleeps[0] >= 6
    assert result == {"collector": "collect-football-data", "status": "success", "season": 2025, "skipped": {},
                      "failed": [], "saved": [
        {"source": "football-data-matches", "key": "raw/football-data-matches/2026-11-08/0300.json"},
        {"source": "football-data-standings", "key": "raw/football-data-standings/2026-11-08/0300.json"},
    ]}
    # 원본을 가공하지 않고 저장
    saved = json.loads((tmp_path / "raw/football-data-matches/2026-11-08/0300.json").read_text(encoding="utf-8"))
    assert saved == {"url": api.calls[0][0]}
    # 결과에 키 값이 들어가지 않는다
    assert "test-token" not in json.dumps(result)


def test_default_season_is_2026(token, tmp_path):
    api = FakeApi()
    collector.handler({}, None, fetch=api, sleep=lambda s: None, store=storage.LocalStorage(tmp_path), now=AT)
    assert api.calls[0][0].endswith("season=2026")


@pytest.mark.parametrize("status", [401, 403, 429])
def test_a_key_plan_or_rate_limit_error_stops_the_remaining_calls(token, tmp_path, caplog, status):
    # 예전에는 HttpError로 끝났다. 이제 status failed이고 남은 source는 부르지 않는다 (8-a)
    api = FakeApi(fail_on="/matches", status=status)
    with caplog.at_level(logging.INFO):
        result = collector.handler({"season": 2025}, None, fetch=api, sleep=lambda s: None,
                                   store=storage.LocalStorage(tmp_path), now=AT)
    assert len(api.calls) == 1
    assert result["status"] == "failed" and result["saved"] == []
    assert [f["source"] for f in result["failed"]] == ["football-data-matches"]
    assert f"HTTP {status}" in result["failed"][0]["error"]
    assert result["skipped"] == {"afterStop": ["football-data-standings"]}
    assert not (tmp_path / "raw").exists()
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1


@pytest.mark.parametrize("error", [lambda url: HttpError(url, 500, "server error"),
                                   lambda url: HttpError(url, 404, "not found"),
                                   lambda url: NetworkError(f"GET {url} failed: TimeoutError")])
def test_other_call_failures_go_on_to_the_next_source(token, tmp_path, error):
    api = FakeApi(fail_on="/matches", error=error)
    result = collector.handler({"season": 2026}, None, fetch=api, sleep=lambda s: None,
                               store=storage.LocalStorage(tmp_path), now=AT)
    assert len(api.calls) == 2 and result["status"] == "failed"
    assert [s["source"] for s in result["saved"]] == ["football-data-standings"]
    assert [f["source"] for f in result["failed"]] == ["football-data-matches"]
    assert result["skipped"] == {}


def test_a_long_error_body_is_cut(token, tmp_path):
    api = FakeApi(fail_on="/matches", error=lambda url: HttpError(url, 500, "x" * 1000))
    result = collector.handler({}, None, fetch=api, sleep=lambda s: None, store=storage.LocalStorage(tmp_path),
                               now=AT)
    assert len(result["failed"][0]["error"]) == 300


def test_errors_that_are_not_call_failures_still_raise(token, tmp_path):
    def broken(url, headers):
        raise KeyError("bug")

    with pytest.raises(KeyError):
        collector.handler({}, None, fetch=broken, sleep=lambda s: None, store=storage.LocalStorage(tmp_path), now=AT)


@pytest.mark.parametrize("season", ["abc", 1999, True])
def test_a_bad_season_event_still_raises_before_any_call(token, tmp_path, season):
    # 런북 6절 실패 연습 1번: {"season": "abc"} → 예외 → epl-lambda-errors. 호출 실패 처리로 바뀌면 안 된다
    api = FakeApi()
    with pytest.raises(ValueError, match="season"):
        collector.handler({"season": season}, None, fetch=api, sleep=lambda s: None,
                          store=storage.LocalStorage(tmp_path), now=AT)
    assert api.calls == [] and not (tmp_path / "reservations").exists()


def test_missing_token_fails_before_any_call(monkeypatch, tmp_path):
    monkeypatch.delenv("FOOTBALL_DATA_TOKEN", raising=False)
    api = FakeApi()
    with pytest.raises(ConfigError, match="FOOTBALL_DATA_TOKEN"):
        collector.handler({}, None, fetch=api, sleep=lambda s: None, store=storage.LocalStorage(tmp_path))
    assert api.calls == []


@pytest.mark.parametrize("season", ["abc", 1999, True, 2026.5, "-1"])
def test_bad_season_is_rejected(token, season):
    with pytest.raises(ValueError):
        collector.parse_season({"season": season})


def test_http_error_message_does_not_contain_headers():
    err = HttpError("https://api.example/x", 403, "nope")
    assert "X-Auth-Token" not in str(err)


def test_reserves_both_sources_before_calling_and_releases_after_failure(token, tmp_path):
    store = storage.LocalStorage(tmp_path)
    store.put(storage.reservation_key(storage.raw_key("football-data-standings", AT)), b"")
    api = FakeApi()
    with pytest.raises(storage.StorageError, match="another run"):
        collector.handler({}, None, fetch=api, sleep=lambda s: None, store=store, now=AT)
    assert api.calls == []  # 두 번째 source 자리를 못 잡아도 첫 호출 전에 멈춘다
    store.delete(storage.reservation_key(storage.raw_key("football-data-standings", AT)))
    result = collector.handler({}, None, fetch=FakeApi(fail_on="standings"), sleep=lambda s: None, store=store,
                               now=AT)
    assert result["status"] == "failed"
    assert list(tmp_path.rglob("*.lock")) == []


@pytest.mark.parametrize(("seconds", "calls"), [(87.9, 0), (88, 1)])
def test_first_call_needs_room_to_delete_both_locks(token, tmp_path, seconds, calls):
    api = FakeApi()
    collector.handler({}, LambdaContext(seconds), fetch=api, sleep=lambda s: None,
                      store=storage.LocalStorage(tmp_path), now=AT)
    assert len(api.calls) == calls  # 시간이 그대로라 두 번째(94.5초 필요)는 부르지 않는다


def test_lambda_time_left_skips_the_remaining_source(token, tmp_path):
    context = LambdaContext(95)  # 자리 파일 2개: 첫 호출 88초(HTTP 30 + 저장 58), 두 번째 94.5초가 필요하다
    api = FakeApi()
    store = storage.LocalStorage(tmp_path)
    result = collector.handler({}, context, fetch=context.timed(api, 20), sleep=lambda s: None, store=store, now=AT)
    assert len(api.calls) == 1 and [s["source"] for s in result["saved"]] == ["football-data-matches"]
    assert result["skipped"] == {"overTime": ["football-data-standings"]} and result["status"] == "failed"
    assert not (tmp_path / "reservations").exists() or not list((tmp_path / "reservations").rglob("*.lock"))
