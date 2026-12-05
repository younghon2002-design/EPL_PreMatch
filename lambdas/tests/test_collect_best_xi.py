"""collect_fpl_history의 베스트 11 단계와 common/fpl의 베스트 11 함수 (가짜 API, DB 없음).

응답은 영훈이 PC에서 받은 13라운드 베스트 11(tests/fixtures/fpl/best_xi_round13.json)을 쓴다.
"""

import copy
import logging
from datetime import datetime, timedelta, timezone

import pytest

from collect_fpl_history import handler as history
from common import fpl, storage
from conftest import LambdaContext, fixture_json
from test_collect_fpl_and_uk import AT, EARLIER, FailingApi, FakeApi, http_403

ROUND13 = fixture_json("best_xi_round13.json", "fpl")
DREAM_TEAM = ROUND13["dreamTeam"]
TEAM_IDS = [p["element"] for p in DREAM_TEAM["team"]]


def event(round_id, finished, data_checked, is_current=False):
    day = datetime(2026, 8, 21, 17, 30, tzinfo=timezone.utc) + timedelta(days=7 * (round_id - 1))
    return {"id": round_id, "deadline_time": day.strftime("%Y-%m-%dT%H:%M:%SZ"), "finished": finished,
            "data_checked": data_checked, "is_current": is_current}


# 1·2: 확정 / 3: 끝났지만 점수 확인 전 / 4: data_checked만 true / 5: 진행 중
EVENTS = [event(1, True, True), event(2, True, True), event(3, True, False), event(4, False, True),
          event(5, False, False, is_current=True)]
BOOTSTRAP = {"events": EVENTS, "elements": ROUND13["elements"]}
# 1라운드 경기 bps: 109(지금 팀 5)는 그때도 5, 113(지금 팀 5)은 그때 팀 12에서 뛰었다(라운드 뒤 이적)
FIXTURES = [
    {"id": 1, "event": 1, "team_h": 5, "team_a": 9, "kickoff_time": "2026-08-22T14:00:00Z", "finished": True,
     "stats": [{"identifier": "bps", "h": [{"value": 30, "element": 109}], "a": [{"value": 20, "element": 232}]}]},
    {"id": 2, "event": 1, "team_h": 12, "team_a": 3, "kickoff_time": "2026-08-22T14:00:00Z", "finished": True,
     "stats": [{"identifier": "goals_scored", "h": [{"value": 1, "element": 566}], "a": []},
               {"identifier": "bps", "h": [{"value": 28, "element": 113}], "a": [{"value": 9, "element": 566}]}]},
]
LIVE_RESPONSES = {"/live/": {"elements": []}}


def dream_team_responses(*rounds, body=None):
    return {f"/dream-team/{r}/": copy.deepcopy(body or DREAM_TEAM) for r in rounds}


def seeded(tmp_path, bootstrap=None):
    st = storage.LocalStorage(tmp_path)
    storage.save_raw(st, "fpl-bootstrap", bootstrap or BOOTSTRAP, EARLIER)
    storage.save_raw(st, "fpl-fixtures", FIXTURES, EARLIER)
    return st


def run(st, api, context=None, now=AT, sleeps=None, rounds=(1,), retry=None):
    sleep = sleeps.append if sleeps is not None else (lambda s: None)
    event = {"rounds": list(rounds)} if retry is None else {"rounds": list(rounds), "bestXiRetry": retry}
    return history.handler(event, context, fetch=api, sleep=sleep, store=st, now=now)


def called(api):
    return [u.removeprefix(fpl.BASE_URL) for u, _ in api.calls]


def save_previous(st, season, rounds, at=EARLIER):
    return storage.save_raw(st, history.BEST_XI_SOURCE, {"season": season, "rounds": rounds}, at)


# 수집

def test_only_finished_and_checked_rounds_are_called_and_saved_with_a_snapshot(tmp_path):
    st = seeded(tmp_path)
    api = FakeApi({**dream_team_responses(1, 2), **LIVE_RESPONSES})
    sleeps = []
    result = run(st, api, sleeps=sleeps)

    # 3(점수 확인 전)·4(끝나지 않음)·5(진행 중)는 부르지 않는다. 베스트 11 다음 history 첫 호출도 간격을 둔다
    assert called(api) == ["/dream-team/1/", "/dream-team/2/", "/event/1/live/"]
    assert sleeps == [fpl.MIN_INTERVAL_SECONDS] * 2
    best = result["bestXi"]
    # 팀을 bps에서 찾은 선수는 1라운드의 109·113·232·566뿐이다: 1라운드 7명 + 2라운드 11명이 bootstrap 팀
    assert best == {"status": "success", "key": "raw/fpl-best-xi/2026-11-09/0300.json", "newRounds": [1, 2],
                    "alreadySaved": [], "calls": 2, "failed": [], "skipped": {}, "gaveUp": [], "retried": [],
                    "teamFromBootstrap": 18}
    assert result["status"] == "success"

    bundle = storage.load_raw(st, best["key"])
    assert bundle["season"] == 2026 and bundle["previousKey"] is None and bundle["newRounds"] == [1, 2]
    assert bundle["bootstrapKey"] == "raw/fpl-bootstrap/2026-11-09/0200.json"
    assert bundle["fixturesKey"] == "raw/fpl-fixtures/2026-11-09/0200.json"
    assert list(bundle["rounds"]) == ["1", "2"] and bundle["failedRounds"] == {}
    round1 = bundle["rounds"]["1"]
    assert round1["event"] == {"id": 1, "deadline_time": "2026-08-21T17:30:00Z", "finished": True,
                               "data_checked": True}
    assert round1["dreamTeam"] == DREAM_TEAM and round1["fetchedAt"] == AT.isoformat()
    assert set(round1["elements"]) == {str(e) for e in TEAM_IDS}   # top_player 453도 11명 안에 있다
    assert round1["elements"]["109"] == {"element_type": 1, "code": 489639, "team": 5, "teamFrom": "fixtures"}
    assert round1["elements"]["113"] == {"element_type": 2, "code": 231416, "team": 12, "teamFrom": "fixtures"}
    assert round1["elements"]["232"] == {"element_type": 2, "code": 512462, "team": 9, "teamFrom": "fixtures"}
    assert round1["elements"]["453"] == {"element_type": 3, "code": 201666, "team": 17, "teamFrom": "bootstrap"}
    # 2라운드 경기는 fixtures에 없다: 모두 bootstrap의 지금 팀
    assert {e["teamFrom"] for e in bundle["rounds"]["2"]["elements"].values()} == {"bootstrap"}
    assert bundle["run"] == {"collector": "collect-fpl-history", "status": "success", "calls": 2, "quota": None,
                             "failed": [], "failedDates": [], "stoppedBy": None, "skipped": {}}
    assert list(tmp_path.rglob("*.lock")) == []


def test_saved_rounds_are_not_called_again_and_are_copied_forward(tmp_path):
    st = seeded(tmp_path)
    stored = {"event": {"id": 1}, "dreamTeam": {"marker": "kept as stored"}, "elements": {}, "fetchedAt": "x"}
    previous = save_previous(st, 2026, {"1": stored})
    api = FakeApi({**dream_team_responses(2), **LIVE_RESPONSES})
    result = run(st, api)

    assert called(api) == ["/dream-team/2/", "/event/1/live/"]
    assert result["bestXi"]["newRounds"] == [2] and result["bestXi"]["alreadySaved"] == [1]
    bundle = storage.load_raw(st, result["bestXi"]["key"])
    assert bundle["previousKey"] == previous and bundle["newRounds"] == [2]
    assert bundle["rounds"]["1"] == stored and list(bundle["rounds"]) == ["1", "2"]


def test_nothing_to_do_takes_no_reservation_makes_no_call_and_saves_nothing(tmp_path):
    st = seeded(tmp_path)
    previous = save_previous(st, 2026, {"1": {}, "2": {}})
    api = FakeApi(LIVE_RESPONSES)
    # 같은 분에 다른 실행이 베스트 11 자리를 잡고 있어도, 할 일이 없으면 자리를 잡지 않으므로 그대로 돈다
    with storage.reserve(st, [storage.raw_key(history.BEST_XI_SOURCE, AT)]):
        result = run(st, api)
    assert called(api) == ["/event/1/live/"]
    assert result["bestXi"] == {"status": "success", "key": None, "newRounds": [], "alreadySaved": [1, 2],
                                "calls": 0, "failed": [], "skipped": {}, "gaveUp": [], "retried": [],
                                "teamFromBootstrap": 0}
    assert storage.keys_of(st, history.BEST_XI_SOURCE) == [previous]


def test_a_bundle_from_another_season_is_ignored(tmp_path):
    st = seeded(tmp_path)
    save_previous(st, 2025, {"1": {}, "2": {}})
    api = FakeApi({**dream_team_responses(1, 2), **LIVE_RESPONSES})
    result = run(st, api)
    assert called(api)[:2] == ["/dream-team/1/", "/dream-team/2/"]
    bundle = storage.load_raw(st, result["bestXi"]["key"])
    assert bundle["previousKey"] is None and result["bestXi"]["alreadySaved"] == []
    assert bundle["rounds"]["1"]["dreamTeam"] == DREAM_TEAM


def test_only_the_latest_bundle_is_read(tmp_path):
    # 누적 스냅숏이라 가장 최근 원본 하나에 저장한 라운드가 다 있다. 더 옛 원본의 라운드는 보지 않는다
    st = seeded(tmp_path)
    save_previous(st, 2026, {"1": {}}, at=EARLIER - timedelta(hours=4))
    save_previous(st, 2026, {"2": {}})
    api = FakeApi({**dream_team_responses(1), **LIVE_RESPONSES})
    result = run(st, api)
    assert called(api)[0] == "/dream-team/1/" and result["bestXi"]["alreadySaved"] == [2]


def test_a_403_round_is_recorded_the_others_are_saved_and_the_next_run_calls_it_again(tmp_path, caplog):
    st = seeded(tmp_path)
    api = FailingApi(http_403, ["/dream-team/1/"], {**dream_team_responses(2), **LIVE_RESPONSES})
    with caplog.at_level(logging.INFO):
        result = run(st, api)
    best = result["bestXi"]
    assert called(api) == ["/dream-team/1/", "/dream-team/2/", "/event/1/live/"]   # 멈추지 않는다
    assert best["status"] == "failed" and best["newRounds"] == [2]
    assert [f["path"] for f in best["failed"]] == ["/dream-team/1/"] and "403" in best["failed"][0]["error"]
    assert result["status"] == "failed" and result["failed"] == []   # history는 그대로 성공했다
    assert storage.load_raw(st, result["key"])["run"]["status"] == "success"
    bundle = storage.load_raw(st, best["key"])
    assert list(bundle["rounds"]) == ["2"] and bundle["run"]["status"] == "failed"
    assert bundle["run"]["failed"] == best["failed"]
    assert bundle["failedRounds"] == {"1": {"attempts": 1, "error": best["failed"][0]["error"][:300]}}
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and "best XI" in errors[0]

    later = FakeApi({**dream_team_responses(1), **LIVE_RESPONSES})
    again = run(st, later, now=AT + timedelta(hours=4))
    assert called(later)[0] == "/dream-team/1/" and again["bestXi"]["newRounds"] == [1]
    # 받은 라운드는 실패 기록에서 지운다
    again_bundle = storage.load_raw(st, again["bestXi"]["key"])
    assert list(again_bundle["rounds"]) == ["1", "2"] and again_bundle["failedRounds"] == {}


# 재시도 상한 (라운드별 실패 횟수는 묶음의 failedRounds)

EMPTY_TEAM = {"top_player": None, "team": []}   # 점수가 아직 없는 라운드의 응답 모양


def gave_up_previous(st, attempts=history.MAX_BEST_XI_ATTEMPTS, season=2026):
    """2라운드는 저장했고 1라운드는 attempts번 실패한 앞 묶음."""
    return storage.save_raw(st, history.BEST_XI_SOURCE,
                            {"season": season, "rounds": {"2": {}},
                             "failedRounds": {"1": {"attempts": attempts, "error": "HTTP 403"}}}, EARLIER)


@pytest.mark.parametrize("failing", [
    lambda: FailingApi(http_403, ["/dream-team/1/"], {**dream_team_responses(2), **LIVE_RESPONSES}),
    lambda: FakeApi({"/dream-team/1/": copy.deepcopy(EMPTY_TEAM), **dream_team_responses(2), **LIVE_RESPONSES}),
], ids=["403", "empty team"])
def test_a_round_failing_three_times_is_given_up_with_a_warning_and_no_failed_run(tmp_path, caplog, failing):
    st = seeded(tmp_path)
    for attempt in range(1, history.MAX_BEST_XI_ATTEMPTS + 1):
        caplog.clear()
        with caplog.at_level(logging.INFO):
            result = run(st, failing(), now=AT + timedelta(hours=4 * (attempt - 1)))
        best = result["bestXi"]
        # 포기하기 전까지는 지금처럼 실패한 실행(ERROR)이다. 세 번째 실패의 ERROR가 '더 부르지 않는다'를 알린다
        assert best["status"] == "failed" and result["status"] == "failed" and best["gaveUp"] == []
        bundle = storage.load_raw(st, best["key"])
        assert bundle["failedRounds"]["1"]["attempts"] == attempt and list(bundle["rounds"]) == ["2"]
        errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
        assert len(errors) == 1
        assert ("will not be called again" in errors[0]) == (attempt == history.MAX_BEST_XI_ATTEMPTS)
    last_key = best["key"]

    api = failing()
    caplog.clear()
    with caplog.at_level(logging.INFO):
        result = run(st, api, now=AT + timedelta(hours=12))
    assert called(api) == ["/event/1/live/"]   # 1라운드는 더 부르지 않는다
    assert result["status"] == "success"
    assert result["bestXi"] == {"status": "success", "key": None, "newRounds": [], "alreadySaved": [2], "calls": 0,
                                "failed": [], "skipped": {}, "gaveUp": [1], "retried": [], "teamFromBootstrap": 0}
    assert storage.latest_raw_key(st, history.BEST_XI_SOURCE) == last_key   # 실패 기록은 앞 묶음에 그대로
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert [r.levelno for r in warnings] == [logging.WARNING] and "bestXiRetry" in warnings[0].getMessage()


def test_a_given_up_round_is_carried_forward_while_other_rounds_are_collected(tmp_path):
    st = seeded(tmp_path)
    storage.save_raw(st, history.BEST_XI_SOURCE,
                     {"season": 2026, "rounds": {}, "failedRounds": {"1": {"attempts": 3, "error": "HTTP 403"}}},
                     EARLIER)
    api = FakeApi({**dream_team_responses(1, 2), **LIVE_RESPONSES})
    best = run(st, api)["bestXi"]
    assert called(api) == ["/dream-team/2/", "/event/1/live/"]
    assert (best["status"], best["newRounds"], best["gaveUp"]) == ("success", [2], [1])
    assert storage.load_raw(st, best["key"])["failedRounds"] == {"1": {"attempts": 3, "error": "HTTP 403"}}


def test_failures_below_the_limit_keep_the_round_called(tmp_path):
    st = seeded(tmp_path)
    gave_up_previous(st, attempts=history.MAX_BEST_XI_ATTEMPTS - 1)
    api = FakeApi({**dream_team_responses(1), **LIVE_RESPONSES})
    best = run(st, api)["bestXi"]
    assert called(api)[0] == "/dream-team/1/" and best["newRounds"] == [1] and best["gaveUp"] == []
    assert storage.load_raw(st, best["key"])["failedRounds"] == {}


def test_bestXiRetry_calls_a_given_up_round_once_more(tmp_path):
    st = seeded(tmp_path)
    gave_up_previous(st)
    api = FakeApi({**dream_team_responses(1), **LIVE_RESPONSES})
    best = run(st, api, retry=[1])["bestXi"]
    assert called(api) == ["/dream-team/1/", "/event/1/live/"]
    assert (best["status"], best["newRounds"], best["retried"], best["gaveUp"]) == ("success", [1], [1], [])
    bundle = storage.load_raw(st, best["key"])
    assert list(bundle["rounds"]) == ["1", "2"] and bundle["failedRounds"] == {}


def test_a_retried_round_that_fails_again_stays_given_up(tmp_path):
    st = seeded(tmp_path)
    gave_up_previous(st)
    best = run(st, FailingApi(http_403, ["/dream-team/1/"], LIVE_RESPONSES), retry=[1])["bestXi"]
    assert best["status"] == "failed" and best["retried"] == [1] and best["gaveUp"] == []
    assert storage.load_raw(st, best["key"])["failedRounds"]["1"]["attempts"] == history.MAX_BEST_XI_ATTEMPTS + 1

    later = FakeApi({**dream_team_responses(1), **LIVE_RESPONSES})
    again = run(st, later, now=AT + timedelta(hours=4))
    assert called(later) == ["/event/1/live/"] and again["bestXi"]["gaveUp"] == [1]


def test_bestXiRetry_calls_only_given_up_rounds_that_are_checked_and_not_saved(tmp_path):
    # 2(저장함)·3(점수 확인 전)·9(아직 없음)는 retry에 있어도 부르지 않는다
    st = seeded(tmp_path)
    gave_up_previous(st)
    api = FakeApi({**dream_team_responses(1, 2, 3), **LIVE_RESPONSES})
    best = run(st, api, retry=[2, 3, 9])["bestXi"]
    assert called(api) == ["/event/1/live/"]
    assert best["gaveUp"] == [1] and best["retried"] == []


def test_a_round_not_called_for_lack_of_time_is_not_an_attempt(tmp_path):
    # 70초면 첫 호출(75초 필요)도 못 한다: 1라운드는 부르지 않았으므로 retried도 아니고 실패 횟수도 그대로다
    st = seeded(tmp_path)
    storage.save_raw(st, history.BEST_XI_SOURCE,
                     {"season": 2026, "rounds": {}, "failedRounds": {"1": {"attempts": 3, "error": "HTTP 403"}}},
                     EARLIER)
    api = FakeApi({**dream_team_responses(1, 2), **LIVE_RESPONSES})
    best = run(st, api, context=LambdaContext(70), retry=[1])["bestXi"]
    assert called(api) == [] and best["skipped"] == {"roundsOverTime": [1, 2]} and best["retried"] == []
    assert storage.load_raw(st, best["key"])["failedRounds"] == {"1": {"attempts": 3, "error": "HTTP 403"}}


@pytest.mark.parametrize("value", [[], "all", 1, [0], [39], [True], ["1"], [1.0]])
def test_bestXiRetry_must_be_a_list_of_round_numbers(tmp_path, value):
    st = seeded(tmp_path)
    api = FakeApi(LIVE_RESPONSES)
    with pytest.raises(history.HistoryError, match="bestXiRetry"):
        run(st, api, retry=value)
    assert api.calls == []


def test_a_new_season_starts_without_the_failure_record(tmp_path):
    st = seeded(tmp_path)
    gave_up_previous(st, season=2025)
    api = FakeApi({**dream_team_responses(1, 2), **LIVE_RESPONSES})
    best = run(st, api)["bestXi"]
    assert called(api)[:2] == ["/dream-team/1/", "/dream-team/2/"] and best["gaveUp"] == []


@pytest.mark.parametrize("record", [["1"], {"1": "x"}, {"1": {"attempts": "3"}}, {"1": {"attempts": True}}])
def test_a_failure_record_of_another_shape_counts_as_no_failure(tmp_path, record):
    st = seeded(tmp_path)
    storage.save_raw(st, history.BEST_XI_SOURCE, {"season": 2026, "rounds": {"2": {}}, "failedRounds": record},
                     EARLIER)
    api = FakeApi({**dream_team_responses(1), **LIVE_RESPONSES})
    best = run(st, api)["bestXi"]
    assert called(api)[0] == "/dream-team/1/" and best["newRounds"] == [1] and best["gaveUp"] == []


# 베스트 11 단계의 예외

def _broken_previous_bundle(st, monkeypatch):
    st.put(storage.raw_key(history.BEST_XI_SOURCE, EARLIER), b"not json")


def _failing_save(st, monkeypatch):
    real = storage.save_raw

    def save_raw(store, source, payload, at=None):
        if source == history.BEST_XI_SOURCE:
            raise storage.StorageError("disk full")
        return real(store, source, payload, at)
    monkeypatch.setattr(storage, "save_raw", save_raw)


@pytest.mark.parametrize("breaks, calls, error", [(_broken_previous_bundle, 0, "JSONDecodeError"),
                                                  (_failing_save, 2, "StorageError: disk full")],
                         ids=["broken previous bundle", "save fails"])
def test_an_error_in_the_best_xi_step_fails_bestXi_and_history_is_still_collected(tmp_path, caplog, monkeypatch,
                                                                                  breaks, calls, error):
    st = seeded(tmp_path)
    breaks(st, monkeypatch)
    api = FakeApi({**dream_team_responses(1, 2), **LIVE_RESPONSES})
    with caplog.at_level(logging.INFO):
        result = run(st, api)
    best = result["bestXi"]
    assert (best["status"], best["key"], best["calls"], best["newRounds"]) == ("failed", None, calls, [])
    assert best["error"].startswith(error)
    # 라운드 기록은 그대로 받아 저장한다. Lambda status는 failed (알람)
    assert called(api)[-1] == "/event/1/live/" and result["status"] == "failed"
    assert result["key"] == "raw/fpl-history/2026-11-09/0300.json"
    assert storage.load_raw(st, result["key"])["run"]["status"] == "success"
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and "best XI step stopped" in errors[0]
    assert list(tmp_path.rglob("*.lock")) == []


def bad(change):
    body = copy.deepcopy(DREAM_TEAM)
    change(body)
    return body


@pytest.mark.parametrize("body, reason", [
    (None, "not an object"),
    (bad(lambda b: b["team"].pop()), "list of 11"),
    (bad(lambda b: b["team"][1].update(element=109)), "repeated element"),
    (bad(lambda b: b["team"][1].update(position=1)), "positions"),
    (bad(lambda b: b["team"][1].update(points=None)), "integer element"),
    (bad(lambda b: b["team"][1].update(points=True)), "integer element"),
    (bad(lambda b: b.pop("top_player")), "top_player"),
    (bad(lambda b: b["top_player"].update(points="15")), "top_player"),
    (bad(lambda b: b["team"][10].update(element=99999)), "not in bootstrap: [99999]"),
    (bad(lambda b: b["top_player"].update(id=88888)), "not in bootstrap: [88888]"),
])
def test_a_body_of_another_shape_is_a_failure_and_not_stored(tmp_path, body, reason):
    st = seeded(tmp_path)
    api = FakeApi({"/dream-team/1/": body, **dream_team_responses(2), **LIVE_RESPONSES})
    result = run(st, api)
    best = result["bestXi"]
    assert best["status"] == "failed" and best["newRounds"] == [2]
    assert best["failed"][0]["path"] == "/dream-team/1/" and reason in best["failed"][0]["error"]
    assert list(storage.load_raw(st, best["key"])["rounds"]) == ["2"]


def test_at_most_max_calls_per_run_and_the_rest_waits_for_the_next_run(tmp_path, caplog):
    events = [event(r, True, True) for r in range(1, 26)]
    st = seeded(tmp_path, {"events": events, "elements": ROUND13["elements"]})
    api = FakeApi({**dream_team_responses(*range(1, 26)), **LIVE_RESPONSES})
    with caplog.at_level(logging.INFO):
        result = run(st, api)
    best = result["bestXi"]
    assert [u for u in called(api) if "dream-team" in u] == [f"/dream-team/{r}/" for r in range(1, 21)]
    assert best["status"] == "success" and best["newRounds"] == list(range(1, 21))
    assert best["skipped"] == {"roundsOverLimit": [21, 22, 23, 24, 25]} and result["status"] == "success"
    assert [r.levelno for r in caplog.records if "best XI limit" in r.getMessage()] == [logging.WARNING]

    later = FakeApi({**dream_team_responses(*range(1, 26)), **LIVE_RESPONSES})
    again = run(st, later, now=AT + timedelta(hours=4))
    assert [u for u in called(later) if "dream-team" in u] == [f"/dream-team/{r}/" for r in range(21, 26)]
    assert len(storage.load_raw(st, again["bestXi"]["key"])["rounds"]) == 25


def test_lambda_time_left_stops_the_rounds_and_saves_what_it_got(tmp_path):
    # 필요한 시간: 첫 호출 75초, 그 뒤 76.5초. 80초에서 1라운드를 부르고(10초) 70초가 남아 2라운드는 부르지 않는다
    st = seeded(tmp_path)
    context = LambdaContext(80)
    api = FakeApi({**dream_team_responses(1, 2), **LIVE_RESPONSES})
    result = run(st, context.timed(api, 10), context=context)
    best = result["bestXi"]
    assert called(api) == ["/dream-team/1/"]
    assert best["status"] == "failed" and best["skipped"] == {"roundsOverTime": [2]} and best["newRounds"] == [1]
    assert list(storage.load_raw(st, best["key"])["rounds"]) == ["1"]
    assert result["status"] == "failed" and result["skipped"] == {"roundsOverTime": [1]}


def test_without_any_round_deadline_nothing_is_called(tmp_path):
    events = [{k: v for k, v in e.items() if k != "deadline_time"} for e in EVENTS]
    st = seeded(tmp_path, {"events": events, "elements": ROUND13["elements"]})
    api = FakeApi(LIVE_RESPONSES)
    result = run(st, api)
    assert called(api) == ["/event/1/live/"] and result["bestXi"]["key"] is None


# common/fpl

def test_checked_rounds_needs_both_flags_to_be_true():
    events = EVENTS + [{"id": 6, "finished": "true", "data_checked": 1}, {"id": 7}]
    assert fpl.checked_rounds(list(reversed(events))) == [1, 2]


@pytest.mark.parametrize("first_deadline, season", [("2026-08-21T17:30:00Z", 2026), ("2027-01-02T12:00:00Z", 2026),
                                                    ("2026-07-01T00:00:00Z", 2026)])
def test_season_of_events_uses_the_earliest_deadline(first_deadline, season):
    events = [{"id": 2, "deadline_time": "2027-05-01T10:00:00Z"}, {"id": 1, "deadline_time": first_deadline}]
    assert fpl.season_of_events(events) == season
    assert fpl.season_of_events([{"id": 1, "deadline_time": None}]) is None


def test_dream_team_problem_accepts_the_real_response():
    assert fpl.dream_team_problem(DREAM_TEAM) is None


def test_teams_by_round_reads_bps_lists_of_that_round_only():
    other_round = {"id": 3, "event": 2, "team_h": 7, "team_a": 8,
                   "stats": [{"identifier": "bps", "h": [{"value": 5, "element": 109}], "a": []}]}
    twice = {"id": 4, "event": 1, "team_h": 14, "team_a": 15,
             "stats": [{"identifier": "bps", "h": [{"value": 5, "element": 109}], "a": []}]}
    assert fpl.teams_by_round(FIXTURES + [other_round], 1) == {109: 5, 232: 9, 113: 12, 566: 3}
    # 한 라운드에 두 팀으로 나오면(그 라운드 안 이적·더블) 팀을 정할 수 없어 뺀다
    assert 109 not in fpl.teams_by_round(FIXTURES + [twice], 1)
    assert fpl.teams_by_round([{"id": 9, "event": 1, "team_h": 1, "team_a": 2}], 1) == {}
