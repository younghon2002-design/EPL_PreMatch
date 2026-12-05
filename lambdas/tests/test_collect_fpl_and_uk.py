"""collect_fpl, collect_fpl_history, collect_football_data_uk (가짜 API, DB 없음)."""

import logging
from datetime import datetime, timezone

import pytest

from collect_football_data_uk import handler as uk
from collect_fpl import handler as fpl_collector
from collect_fpl_history import handler as history
from common import fpl, http, storage
from common.http import BadResponse, HttpError, NetworkError
from conftest import LambdaContext

AT = datetime(2026, 11, 9, 3, 0, tzinfo=timezone.utc)
EARLIER = datetime(2026, 11, 9, 2, 0, tzinfo=timezone.utc)

# 팀 1·2·3·4. 라운드 1: 1-2, 3-4 / 라운드 2: 1-3, 2-4, 그리고 1-4(더블)
FIXTURES = [
    {"id": 101, "event": 1, "team_h": 1, "team_a": 2, "kickoff_time": "2026-08-22T14:00:00Z", "finished": True},
    {"id": 102, "event": 1, "team_h": 3, "team_a": 4, "kickoff_time": "2026-08-22T14:00:00Z", "finished": True},
    {"id": 201, "event": 2, "team_h": 1, "team_a": 3, "kickoff_time": "2026-08-29T14:00:00Z", "finished": True},
    {"id": 202, "event": 2, "team_h": 2, "team_a": 4, "kickoff_time": "2026-08-29T14:00:00Z", "finished": True},
    {"id": 203, "event": 2, "team_h": 4, "team_a": 1, "kickoff_time": "2026-09-01T19:00:00Z", "finished": True},
]
BOOTSTRAP = {
    "events": [{"id": 1, "finished": True, "is_current": False}, {"id": 2, "finished": True, "is_current": False},
               {"id": 3, "finished": False, "is_current": True}, {"id": 4, "finished": False, "is_current": False}],
    "elements": [
        {"id": 1, "team": 1, "team_join_date": "2024-07-01"},   # 그대로 (라운드 2 더블)
        {"id": 2, "team": 3, "team_join_date": "2024-07-01"},   # 라운드 1 경기(1-2)에 지금 팀 3이 없음 → 이적
        {"id": 3, "team": 2, "team_join_date": "2026-08-25"},   # 1-2 경기 뒤 1에서 2로 이적(맞붙은 두 팀 사이)
        {"id": 4, "team": 4, "team_join_date": "2024-07-01"},   # 0분 → 판단하지 않음
    ],
}


def live_element(element_id, minutes, *fixture_ids):
    return {"id": element_id, "stats": {"minutes": minutes},
            "explain": [{"fixture": f, "stats": []} for f in fixture_ids]}


LIVE = {
    "1": {"elements": [live_element(1, 90, 101), live_element(2, 90, 101), live_element(3, 80, 101),
                       live_element(4, 0, 102)]},
    "2": {"elements": [live_element(1, 160, 201, 203), live_element(2, 90, 201), live_element(3, 90, 202),
                       live_element(4, 0, 202, 203)]},
}


class FakeApi:

    def __init__(self, responses=None):
        self.calls = []
        self.responses = responses or {}

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        for suffix, body in self.responses.items():
            if url.endswith(suffix):
                return body
        return {"url": url}


# split_reason / summary_needs

def test_summary_needs_double_and_both_kinds_of_transfer():
    assert fpl.summary_needs(LIVE, BOOTSTRAP, FIXTURES) == {1: "double", 2: "transfer", 3: "transfer"}


def test_split_reason_unknown_fixture_or_element():
    by_fixture = {f["id"]: f for f in FIXTURES}
    by_element = {e["id"]: e for e in BOOTSTRAP["elements"]}
    assert fpl.split_reason(live_element(1, 90, 999), by_fixture, by_element) == "unknown"
    assert fpl.split_reason(live_element(99, 90, 101), by_fixture, by_element) == "unknown"
    assert fpl.split_reason(live_element(1, 90), by_fixture, by_element) == "unknown"
    assert fpl.split_reason(live_element(1, 90, 101), by_fixture, by_element) is None


# pick_rounds

@pytest.mark.parametrize(("event", "expected"), [
    ({}, [2, 3]),                      # 끝난 마지막 + 진행 중
    ({"rounds": "all"}, [1, 2, 3]),    # 시작된 라운드 전체
    ({"rounds": [2, 1, 2]}, [1, 2]),
])
def test_pick_rounds(event, expected):
    assert history.pick_rounds(event, BOOTSTRAP["events"]) == expected


@pytest.mark.parametrize("rounds", [[0], [39], ["1"], [True], [], "some"])
def test_pick_rounds_rejects_bad_values(rounds):
    with pytest.raises(history.HistoryError):
        history.pick_rounds({"rounds": rounds}, BOOTSTRAP["events"])


# collect_fpl

def test_collect_fpl_saves_bootstrap_and_fixtures(tmp_path):
    api = FakeApi()
    sleeps = []
    result = fpl_collector.handler({}, None, fetch=api, sleep=sleeps.append, store=storage.LocalStorage(tmp_path),
                                   now=AT)
    assert [u for u, _ in api.calls] == ["https://fantasy.premierleague.com/api/bootstrap-static/",
                                         "https://fantasy.premierleague.com/api/fixtures/"]
    assert all(h["User-Agent"] == "EPL-PreMatch-student-project" for _, h in api.calls)
    assert sleeps == [fpl.MIN_INTERVAL_SECONDS] and sleeps[0] >= 1
    assert [s["key"] for s in result["saved"]] == ["raw/fpl-bootstrap/2026-11-09/0300.json",
                                                    "raw/fpl-fixtures/2026-11-09/0300.json"]


class FailingApi(FakeApi):
    """경로에 fail_on이 들어 있으면 error를 낸다 (FPL bootstrap-static 간헐 403 흉내)."""

    def __init__(self, error, fail_on, responses=None):
        super().__init__(responses)
        self.error, self.fail_on = error, fail_on

    def __call__(self, url, headers):
        if any(part in url for part in self.fail_on):
            self.calls.append((url, headers))
            raise self.error(url)
        return super().__call__(url, headers)


def http_403(url):
    return HttpError(url, 403, "<html>" + "blocked " * 100 + "</html>")


@pytest.mark.parametrize("error", [http_403, lambda url: NetworkError(f"GET {url} failed: TimeoutError"),
                                   lambda url: BadResponse(f"GET {url} returned non-JSON")])
def test_collect_fpl_bootstrap_failure_is_a_failed_run_and_fixtures_are_still_saved(tmp_path, caplog, error):
    st = storage.LocalStorage(tmp_path)
    api = FailingApi(error, ["/bootstrap-static/"])
    with caplog.at_level(logging.INFO):
        result = fpl_collector.handler({}, None, fetch=api, sleep=lambda s: None, store=st, now=AT)
    assert result["status"] == "failed"
    assert [s["source"] for s in result["saved"]] == ["fpl-fixtures"]
    assert [f["source"] for f in result["failed"]] == ["fpl-bootstrap"]
    assert len(result["failed"][0]["error"]) <= http.MAX_FAILURE_TEXT
    assert storage.keys_of(st, "fpl-bootstrap") == [] and len(storage.keys_of(st, "fpl-fixtures")) == 1
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and "fpl-bootstrap" in errors[0].getMessage()  # 실행당 한 줄 (FailedRuns가 센다)
    assert list(tmp_path.rglob("*.lock")) == []


def test_collect_fpl_both_calls_failing_saves_nothing(tmp_path):
    st = storage.LocalStorage(tmp_path)
    api = FailingApi(http_403, ["/bootstrap-static/", "/fixtures/"])
    result = fpl_collector.handler({}, None, fetch=api, sleep=lambda s: None, store=st, now=AT)
    assert (result["status"], result["saved"]) == ("failed", [])
    assert [f["source"] for f in result["failed"]] == ["fpl-bootstrap", "fpl-fixtures"]
    assert len(api.calls) == 2  # 멈추지 않고 fixtures도 불렀다


def test_collect_fpl_success_has_an_empty_failed_list(tmp_path):
    result = fpl_collector.handler({}, None, fetch=FakeApi(), sleep=lambda s: None,
                                   store=storage.LocalStorage(tmp_path), now=AT)
    assert (result["status"], result["failed"]) == ("success", [])


def test_collect_fpl_errors_that_are_not_call_failures_still_raise(tmp_path):
    # 코드 오류는 FetchError가 아니다: status로 덮지 않는다 (Lambda Errors 알람)
    def broken(url, headers):
        raise KeyError("bug")

    with pytest.raises(KeyError):
        fpl_collector.handler({}, None, fetch=broken, sleep=lambda s: None, store=storage.LocalStorage(tmp_path),
                              now=AT)


def test_collect_fpl_second_run_in_the_same_minute_still_raises(tmp_path):
    st = storage.LocalStorage(tmp_path)
    fpl_collector.handler({}, None, fetch=FakeApi(), sleep=lambda s: None, store=st, now=AT)
    with pytest.raises(storage.StorageError):
        fpl_collector.handler({}, None, fetch=FakeApi(), sleep=lambda s: None, store=st, now=AT)


# collect_fpl_history

def seeded_store(tmp_path):
    st = storage.LocalStorage(tmp_path)
    storage.save_raw(st, "fpl-bootstrap", BOOTSTRAP, EARLIER)
    storage.save_raw(st, "fpl-fixtures", FIXTURES, EARLIER)
    return st


def test_history_fetches_live_then_only_needed_summaries_and_saves_one_bundle(tmp_path):
    st = seeded_store(tmp_path)
    api = FakeApi({"/event/1/live/": LIVE["1"], "/event/2/live/": LIVE["2"]})
    sleeps = []
    result = history.handler({"rounds": [1, 2]}, None, fetch=api, sleep=sleeps.append, store=st, now=AT)

    assert [u.removeprefix(fpl.BASE_URL) for u, _ in api.calls] == [
        "/event/1/live/", "/event/2/live/", "/element-summary/1/", "/element-summary/2/", "/element-summary/3/"]
    assert len(sleeps) == 4 and all(s >= 1 for s in sleeps)
    assert result == {"collector": "collect-fpl-history", "status": "success", "skipped": {},
                      "key": "raw/fpl-history/2026-11-09/0300.json",
                      "rounds": [1, 2], "liveCalls": 2, "elementSummaryCalls": 3, "doubleRoundPlayers": 1,
                      "transferredPlayers": 2, "unknownPlayers": 0, "summariesNotFetched": [], "failed": [],
                      # 가짜 bootstrap에 data_checked가 없다: 확정 라운드가 없어 베스트 11은 부르지도 저장하지도 않는다
                      "bestXi": {"status": "success", "key": None, "newRounds": [], "alreadySaved": [], "calls": 0,
                                 "failed": [], "skipped": {}, "gaveUp": [], "retried": [], "teamFromBootstrap": 0}}
    assert storage.keys_of(st, history.BEST_XI_SOURCE) == []
    bundle = storage.load_raw(st, result["key"])
    assert bundle["bootstrapKey"] == "raw/fpl-bootstrap/2026-11-09/0200.json"
    assert bundle["fixturesKey"] == "raw/fpl-fixtures/2026-11-09/0200.json"
    assert set(bundle["live"]) == {"1", "2"} and set(bundle["elementSummaries"]) == {"1", "2", "3"}
    assert bundle["summaryReasons"] == {"1": "double", "2": "transfer", "3": "transfer"}


def test_history_stops_at_max_summaries_and_saves_what_it_got(tmp_path):
    st = seeded_store(tmp_path)
    api = FakeApi({"/event/1/live/": LIVE["1"], "/event/2/live/": LIVE["2"]})
    result = history.handler({"rounds": [1, 2], "maxSummaries": 2}, None, fetch=api, sleep=lambda s: None, store=st,
                             now=AT)
    assert [u.removeprefix(fpl.BASE_URL) for u, _ in api.calls][2:] == ["/element-summary/1/", "/element-summary/2/"]
    assert result["elementSummaryCalls"] == 2 and result["summariesNotFetched"] == [3]
    bundle = storage.load_raw(st, result["key"])
    assert set(bundle["elementSummaries"]) == {"1", "2"} and bundle["summariesNotFetched"] == [3]
    assert bundle["summaryReasons"]["3"] == "transfer"  # 받지 못한 선수도 이유는 남긴다


@pytest.mark.parametrize("value", [0, 601, "150", True])
def test_history_bad_max_summaries_fails_before_calling(tmp_path, value):
    api = FakeApi()
    with pytest.raises(history.HistoryError, match="maxSummaries"):
        history.handler({"maxSummaries": value}, None, fetch=api, sleep=lambda s: None, store=seeded_store(tmp_path),
                        now=AT)
    assert api.calls == []


def test_history_requires_collect_fpl_first(tmp_path):
    api = FakeApi()
    with pytest.raises(history.HistoryError, match="collect_fpl"):
        history.handler({}, None, fetch=api, sleep=lambda s: None, store=storage.LocalStorage(tmp_path), now=AT)
    assert api.calls == []


# collect_football_data_uk

def test_uk_saves_csv_bytes_as_is(tmp_path):
    body = "Div,Date,HomeTeam,AwayTeam,HxG,AxG\r\nE0,22/08/2026,Arsenal,Coventry,2.1,0.4\r\n".encode("utf-8")
    calls = []

    def fetch(url, headers):
        calls.append(url)
        return body

    st = storage.LocalStorage(tmp_path)
    result = uk.handler({}, None, fetch=fetch, store=st, now=AT)
    # www 없는 주소: www는 302로 여기로 보내는데 common/http.py는 리디렉션을 따라가지 않는다
    assert calls == ["https://football-data.co.uk/mmz4281/2627/E0.csv"]
    assert result["key"] == "raw/football-data-uk-e0/2026-11-09/0300.csv"
    assert storage.load_raw_bytes(st, result["key"]) == body
    assert storage.latest_raw_key(st, "football-data-uk-e0") == result["key"]


@pytest.mark.parametrize("fetch", [lambda u, h: (_ for _ in ()).throw(http_403(u)), lambda u, h: b""],
                         ids=["http-403", "empty-csv"])
def test_uk_a_failed_call_or_empty_csv_is_a_failed_run(tmp_path, caplog, fetch):
    st = storage.LocalStorage(tmp_path)
    with caplog.at_level(logging.INFO):
        result = uk.handler({}, None, fetch=fetch, store=st, now=AT)
    assert (result["status"], result["key"], result["bytes"]) == ("failed", None, 0)
    assert [f["source"] for f in result["failed"]] == [uk.SOURCE]
    assert len(result["failed"][0]["error"]) <= http.MAX_FAILURE_TEXT
    assert storage.keys_of(st, uk.SOURCE) == [] and list(tmp_path.rglob("*.lock")) == []
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1


def test_uk_errors_that_are_not_call_failures_still_raise(tmp_path):
    def broken(url, headers):
        raise KeyError("bug")

    with pytest.raises(KeyError):
        uk.handler({}, None, fetch=broken, store=storage.LocalStorage(tmp_path), now=AT)


@pytest.mark.parametrize("season", ["26/27", "abc", 2627.0, ""])
def test_uk_bad_season(tmp_path, season):
    with pytest.raises(ValueError):
        uk.handler({"season": season}, None, fetch=lambda u, h: b"x", store=storage.LocalStorage(tmp_path), now=AT)


# 남은 실행 시간 (common/deadline.py)

def test_collect_fpl_lambda_time_left_skips_fixtures(tmp_path):
    # 자리 파일 2개라 저장 여유 58초: 첫 호출 88초, 두 번째 89.5초(간격 1.5초)가 필요하다
    context = LambdaContext(95)
    api = FakeApi()
    result = fpl_collector.handler({}, context, fetch=context.timed(api, 20), sleep=lambda s: None,
                                   store=storage.LocalStorage(tmp_path), now=AT)
    assert len(api.calls) == 1 and result["skipped"] == {"overTime": ["fpl-fixtures"]}
    assert result["status"] == "failed"


@pytest.mark.parametrize(("seconds", "calls"), [(87.9, 0), (88, 1)])
def test_collect_fpl_first_call_needs_room_to_delete_both_locks(tmp_path, seconds, calls):
    # 마지막 호출 뒤: 원본 PUT + (412면) HEAD + 자리 파일 DELETE × 2 = 4 × 13초 + 6 = 58초, HTTP 30초
    api = FakeApi()
    fpl_collector.handler({}, LambdaContext(seconds), fetch=api, sleep=lambda s: None,
                          store=storage.LocalStorage(tmp_path), now=AT)
    assert len(api.calls) == calls  # 시간이 그대로라 두 번째(89.5초 필요)는 부르지 않는다


def test_history_a_failed_live_round_is_recorded_and_the_rest_is_saved(tmp_path, caplog):
    st = seeded_store(tmp_path)
    api = FailingApi(http_403, ["/event/1/live/"], {"/event/2/live/": LIVE["2"]})
    with caplog.at_level(logging.INFO):
        result = history.handler({"rounds": [1, 2]}, None, fetch=api, sleep=lambda s: None, store=st, now=AT)
    assert result["status"] == "failed" and result["rounds"] == [2]
    assert [f["path"] for f in result["failed"]] == ["/event/1/live/"]
    assert len(result["failed"][0]["error"]) <= http.MAX_FAILURE_TEXT
    bundle = storage.load_raw(st, result["key"])
    assert set(bundle["live"]) == {"2"}
    assert bundle["run"]["status"] == "failed" and bundle["run"]["failed"] == result["failed"]
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1
    assert list(tmp_path.rglob("*.lock")) == []


def test_history_a_failed_element_summary_is_not_fetched_and_the_others_are(tmp_path):
    st = seeded_store(tmp_path)
    api = FailingApi(lambda url: NetworkError(f"GET {url} failed: TimeoutError"), ["/element-summary/2/"],
                     {"/event/1/live/": LIVE["1"], "/event/2/live/": LIVE["2"]})
    result = history.handler({"rounds": [1, 2]}, None, fetch=api, sleep=lambda s: None, store=st, now=AT)
    assert result["status"] == "failed" and result["summariesNotFetched"] == [2]
    assert [f["path"] for f in result["failed"]] == ["/element-summary/2/"]
    bundle = storage.load_raw(st, result["key"])
    assert set(bundle["elementSummaries"]) == {"1", "3"} and bundle["summariesNotFetched"] == [2]
    assert len(api.calls) == 5  # 멈추지 않는다


def test_history_every_call_failing_still_saves_a_bundle_with_the_run(tmp_path):
    st = seeded_store(tmp_path)
    api = FailingApi(http_403, ["/event/"])
    result = history.handler({"rounds": [1, 2]}, None, fetch=api, sleep=lambda s: None, store=st, now=AT)
    bundle = storage.load_raw(st, result["key"])
    assert result["status"] == "failed" and bundle["live"] == {} and len(bundle["run"]["failed"]) == 2


def test_history_a_null_summary_body_is_kept_not_counted_as_a_failed_call(tmp_path):
    # JSON null은 호출 실패가 아니다(응답 모양 문제, 범위 밖): run.failed에 넣지 않고 받은 대로 둔다
    st = seeded_store(tmp_path)
    api = FakeApi({"/event/1/live/": LIVE["1"], "/event/2/live/": LIVE["2"], "/element-summary/2/": None})
    result = history.handler({"rounds": [1, 2]}, None, fetch=api, sleep=lambda s: None, store=st, now=AT)
    bundle = storage.load_raw(st, result["key"])
    assert result["failed"] == [] and result["summariesNotFetched"] == []
    assert "2" in bundle["elementSummaries"] and bundle["elementSummaries"]["2"] is None


def test_history_errors_that_are_not_call_failures_still_raise(tmp_path):
    def broken(url, headers):
        raise KeyError("bug")

    with pytest.raises(KeyError):
        history.handler({"rounds": [1]}, None, fetch=broken, sleep=lambda s: None, store=seeded_store(tmp_path),
                        now=AT)


def test_history_lambda_time_left_stops_summaries_and_saves_the_rest(tmp_path):
    # 필요한 시간: 첫 호출 75초, 그 뒤 76.5초(간격 1.5초). 호출마다 10초 → 106·96·86초에서 부르고 76초에서 멈춘다
    st = seeded_store(tmp_path)
    context = LambdaContext(106)
    api = FakeApi({"/event/1/live/": LIVE["1"], "/event/2/live/": LIVE["2"]})
    result = history.handler({"rounds": [1, 2]}, context, fetch=context.timed(api, 10), sleep=lambda s: None,
                             store=st, now=AT)
    assert [u.removeprefix(fpl.BASE_URL) for u, _ in api.calls] == [
        "/event/1/live/", "/event/2/live/", "/element-summary/1/"]
    assert result["status"] == "failed" and result["skipped"] == {"summariesOverTime": [2, 3]}
    bundle = storage.load_raw(st, result["key"])
    assert set(bundle["elementSummaries"]) == {"1"} and bundle["summariesNotFetched"] == [2, 3]
    assert bundle["run"] == {"collector": "collect-fpl-history", "status": "failed", "calls": 3, "quota": None,
                             "failed": [], "failedDates": [], "stoppedBy": None,
                             "skipped": {"summariesOverTime": [2, 3]}}


def test_history_lambda_time_left_before_any_round(tmp_path):
    st = seeded_store(tmp_path)
    api = FakeApi()
    result = history.handler({"rounds": [1, 2]}, LambdaContext(30), fetch=api, sleep=lambda s: None, store=st, now=AT)
    assert api.calls == [] and result["rounds"] == [] and result["skipped"] == {"roundsOverTime": [1, 2]}
    assert storage.load_raw(st, result["key"])["live"] == {}


def test_uk_lambda_time_left_does_not_call(tmp_path):
    calls = []
    st = storage.LocalStorage(tmp_path)
    result = uk.handler({}, LambdaContext(74), fetch=lambda u, h: calls.append(u) or b"x", store=st, now=AT)
    assert calls == [] and result["status"] == "failed" and result["skipped"] == {"overTime": [uk.SOURCE]}
    assert storage.keys_of(st, uk.SOURCE) == []
