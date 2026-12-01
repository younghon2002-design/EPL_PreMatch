"""collect-player-info (12-1 선수 정보): event 모양, fd-squads·af-squads 받기. 외부 호출은 가짜로 바꾼다."""

import json
import logging
from datetime import datetime, timezone

import pytest

from collect_player_info import handler as info
from common import api_football as af
from common import storage
from common.config import ConfigError
from common.http import HttpError, NetworkError
from common.teams import FOOTBALL_DATA_TO_API_FOOTBALL
from conftest import LambdaContext

AT = datetime(2026, 12, 2, 1, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("FOOTBALL_DATA_TOKEN", "fd-test-token")
    monkeypatch.setenv("APIFOOTBALL_KEY", "af-test-key")


# event

def test_mode_is_required_and_known():
    for event in (None, [], {}, {"mode": "squads"}, {"mode": None}):
        with pytest.raises(ValueError):
            info.parse_event(event)


def test_each_mode_takes_only_its_keys():
    assert info.parse_event({"mode": "fd-squads"}) == ("fd-squads", {})
    with pytest.raises(ValueError, match="does not take teams"):
        info.parse_event({"mode": "fd-squads", "teams": [57]})
    with pytest.raises(ValueError, match="does not take limit"):
        info.parse_event({"mode": "af-squads", "limit": 5})


def test_af_squads_teams_default_to_all_twenty_in_a_fixed_order():
    mode, settings = info.parse_event({"mode": "af-squads"})
    assert mode == "af-squads" and settings["teams"] == tuple(FOOTBALL_DATA_TO_API_FOOTBALL)
    assert len(settings["teams"]) == 20
    assert info.parse_event({"mode": "af-squads", "teams": [65, 57]})[1]["teams"] == (65, 57)


@pytest.mark.parametrize("teams", [[], [57, 57], [999], ["57"], [True], 57, {"team": 57}])
def test_af_squads_rejects_bad_teams(teams):
    with pytest.raises(ValueError):
        info.parse_event({"mode": "af-squads", "teams": teams})


# fd-squads

FD_BODY = {"count": 2, "season": {"id": 2412}, "teams": [
    {"id": 57, "tla": "ARS", "squad": [{"id": 1, "name": "A", "dateOfBirth": "2001-09-05", "nationality": "England"}]},
    {"id": 65, "tla": "MCI", "squad": [{"id": 2, "name": "B", "dateOfBirth": "2000-01-02", "nationality": "Norway"},
                                       {"id": 3, "name": "C", "dateOfBirth": "1999-03-04", "nationality": "Spain"}]}]}


class FdApi:

    def __init__(self, body=FD_BODY, error=None):
        self.calls, self.body, self.error = [], body, error

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        if self.error:
            raise self.error
        return self.body


def test_fd_squads_saves_the_response_as_it_is(store):
    api = FdApi()
    result = info.handler({"mode": "fd-squads"}, None, fetch=api, store=store, now=AT)
    assert api.calls == [("https://api.football-data.org/v4/competitions/PL/teams",
                          {"X-Auth-Token": "fd-test-token"})]
    assert result == {"collector": "collect-player-info", "mode": "fd-squads", "status": "success",
                      "key": "raw/football-data-teams/2026-12-02/0130.json", "teams": 2, "players": 3,
                      "failed": [], "skipped": {}}
    assert storage.load_raw(store, result["key"]) == FD_BODY
    assert "fd-test-token" not in json.dumps(result)


@pytest.mark.parametrize("api", [FdApi(error=HttpError("u", 403, "restricted")),
                                 FdApi(error=NetworkError("u", "down")),
                                 FdApi(body={"message": "no teams"}), FdApi(body=["not", "an", "object"])])
def test_fd_squads_failure_saves_nothing_and_logs_one_error(store, caplog, api):
    with caplog.at_level(logging.INFO):
        result = info.handler({"mode": "fd-squads"}, None, fetch=api, store=store, now=AT)
    assert result["status"] == "failed" and result["key"] is None
    assert result["failed"][0]["source"] == "football-data-teams"
    assert storage.keys_of(store, "football-data-teams") == []
    assert [r.levelname for r in caplog.records].count("ERROR") == 1


def test_fd_squads_without_time_left_does_not_call(store):
    api = FdApi()
    result = info.handler({"mode": "fd-squads"}, LambdaContext(74), fetch=api, store=store, now=AT)
    assert api.calls == [] and result["status"] == "failed"
    assert result["skipped"] == {"overTime": ["football-data-teams"]}


# af-squads

def squad(api_team_id, *numbers):
    return {"get": "players/squads", "parameters": {"team": str(api_team_id)}, "errors": [], "results": 1,
            "response": [{"team": {"id": api_team_id, "name": f"team {api_team_id}"},
                          "players": [{"id": api_team_id * 100 + n, "name": f"P{n}", "age": 20 + n, "number": n,
                                       "position": "Midfielder", "photo": "x"} for n in numbers]}]}


class SquadApi:
    """(응답, 헤더). by_team[API 팀 ID]에 예외나 다른 응답을 넣는다. day_remaining이면 첫 응답의 남은 수, 호출마다 1씩 준다."""

    def __init__(self, by_team=None, day_remaining=None):
        self.calls, self.by_team, self.day_remaining = [], by_team or {}, day_remaining

    def __call__(self, url, headers):
        assert url.startswith(af.BASE_URL + "/players/squads?team=")
        assert headers == {"x-apisports-key": "af-test-key"}
        api_team_id = int(url.rsplit("=", 1)[1])
        self.calls.append(api_team_id)
        body = self.by_team.get(api_team_id, squad(api_team_id, 1, 7))
        if isinstance(body, Exception):
            raise body
        if self.day_remaining is None:
            return body, {}
        return body, {"x-ratelimit-requests-limit": "100",
                      "x-ratelimit-requests-remaining": str(self.day_remaining - len(self.calls) + 1)}


def run_squads(store, api, event=None, context=None):
    sleeps = []
    result = info.handler(event or {"mode": "af-squads"}, context, fetch=api, sleep=sleeps.append, store=store,
                          now=AT)
    return result, sleeps


def test_missing_keys_stop_before_any_call(store, monkeypatch):
    monkeypatch.delenv("FOOTBALL_DATA_TOKEN")
    monkeypatch.delenv("APIFOOTBALL_KEY")
    fd, squads = FdApi(), SquadApi()
    with pytest.raises(ConfigError):
        info.handler({"mode": "fd-squads"}, None, fetch=fd, store=store, now=AT)
    with pytest.raises(ConfigError):
        run_squads(store, squads)
    assert fd.calls == [] and squads.calls == []


def test_af_squads_fetches_every_team_once_with_the_gap(store):
    api = SquadApi()
    result, sleeps = run_squads(store, api)
    assert api.calls == list(FOOTBALL_DATA_TO_API_FOOTBALL.values()) and len(api.calls) == 20
    assert sleeps == [af.MIN_INTERVAL_SECONDS] * 19
    assert result["status"] == "success" and result["saved"] == list(FOOTBALL_DATA_TO_API_FOOTBALL)
    assert result["key"] == "raw/api-football-squads/2026-12-02/0130.json"
    bundle = storage.load_raw(store, result["key"])
    assert bundle["teams"]["57"] == squad(42, 1, 7) and len(bundle["teams"]) == 20
    assert bundle["fetchedAt"] == AT.isoformat()
    assert bundle["run"]["status"] == "success" and bundle["run"]["calls"] == 20
    assert bundle["run"]["requested"] == list(FOOTBALL_DATA_TO_API_FOOTBALL)
    assert "af-test-key" not in json.dumps(bundle) + json.dumps(result)


def test_af_squads_only_the_given_teams(store):
    api = SquadApi()
    result, _ = run_squads(store, api, {"mode": "af-squads", "teams": [65, 57]})
    assert api.calls == [50, 42] and result["saved"] == [65, 57]


def test_af_squads_keeps_30_daily_calls_for_the_scheduled_collection(store, caplog):
    api = SquadApi(day_remaining=33)  # 응답마다 남은 수 33, 32, 31, 30
    with caplog.at_level(logging.INFO):
        result, _ = run_squads(store, api)
    assert len(api.calls) == 4 and result["quota"]["dayRemaining"] == info.AF_KEEP_REMAINING
    rest = list(FOOTBALL_DATA_TO_API_FOOTBALL)[4:]
    assert result["status"] == "partial" and result["skipped"] == {"keepRemaining": rest}
    run = storage.load_raw(store, result["key"])["run"]
    assert run["status"] == "partial" and str(rest) in run["problem"]
    assert "ERROR" not in [r.levelname for r in caplog.records]


def test_af_squads_never_goes_over_20_calls_even_with_plenty_left(store, monkeypatch):
    monkeypatch.setattr(info, "AF_SQUADS_MAX_CALLS", 3)
    api = SquadApi(day_remaining=100)
    result, _ = run_squads(store, api)
    assert len(api.calls) == 3 and result["skipped"] == {"overLimit": list(FOOTBALL_DATA_TO_API_FOOTBALL)[3:]}
    assert result["status"] == "success"


def test_af_squads_a_failed_team_does_not_stop_the_others(store, caplog):
    api = SquadApi(by_team={42: HttpError("u", 503, "busy"), 50: squad(51, 1)})  # 맨시티 자리에 다른 팀 명단
    with caplog.at_level(logging.INFO):
        result, _ = run_squads(store, api, {"mode": "af-squads", "teams": [57, 65, 61]})
    assert api.calls == [42, 50, 49] and result["saved"] == [61]
    assert [f["team"] for f in result["failed"]] == [57, 65] and "not 50" in result["failed"][1]["error"]
    assert result["status"] == "failed" and [r.levelname for r in caplog.records].count("ERROR") == 1
    assert list(storage.load_raw(store, result["key"])["teams"]) == ["61"]


def test_af_squads_daily_limit_error_stops_the_remaining_teams(store):
    api = SquadApi(by_team={50: {"errors": {"requests": "limit reached"}, "response": []}})
    result, _ = run_squads(store, api, {"mode": "af-squads", "teams": [57, 65, 61, 62]})
    assert api.calls == [42, 50] and result["skipped"] == {"afterStop": [61, 62]}
    assert "requests" in result["stoppedBy"] and result["status"] == "failed" and result["saved"] == [57]


def test_af_squads_empty_or_odd_squad_fails_that_team(store):
    empty = {"errors": [], "response": []}
    odd = {"errors": [], "response": [{"team": {"id": 42}}]}
    two = {"errors": [], "response": squad(42, 1)["response"] + squad(51, 1)["response"]}
    for minute, body in enumerate((empty, odd, two)):
        result = info.handler({"mode": "af-squads", "teams": [57]}, None, fetch=SquadApi(by_team={42: body}),
                              sleep=lambda s: None, store=store, now=AT.replace(minute=minute))
        assert result["status"] == "failed" and result["saved"] == [] and result["failed"][0]["team"] == 57


def test_af_squads_short_on_time_saves_what_it_got(store):
    context = LambdaContext(400)
    api = SquadApi()
    result, _ = run_squads(store, context.timed(api, 100), context=context)
    # 첫 호출 75초, 그 뒤 81.5초가 남아야 한다. 호출마다 100초씩 줄면 400·300·200·100초에 부르고 0초에 멈춘다
    assert len(api.calls) == 4 and result["status"] == "failed"
    assert result["skipped"] == {"overTime": list(FOOTBALL_DATA_TO_API_FOOTBALL)[4:]}
    assert storage.load_raw(store, result["key"])["run"]["skipped"] == result["skipped"]
