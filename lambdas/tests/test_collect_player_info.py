"""collect-player-info (12-1 선수 정보): event 모양, fd-squads·af-squads 받기. 외부 호출은 가짜로 바꾼다."""

import json
import logging
from datetime import datetime, timezone

import pytest

from collect_player_info import handler as info
from common import api_football as af
from common import storage, wiki
from common.config import ConfigError
from common.http import HttpError, NetworkError, TooLarge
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


# wiki-transfers

def wiki_page(title, revid=1300000001, text="{| class=\"wikitable\"\n|}"):
    return {"parse": {"title": title, "pageid": 1, "revid": revid, "redirects": [], "wikitext": text}}


class WikiApi:
    """action=parse 주소의 page로 응답을 고른다. by_title[제목]에 예외나 다른 응답을 넣는다."""

    def __init__(self, by_title=None):
        self.calls, self.by_title = [], by_title or {}

    def __call__(self, url, headers, max_bytes=None, total_seconds=None):
        from urllib.parse import parse_qs, urlsplit
        assert headers == {"User-Agent": wiki.USER_AGENT} and "@" not in headers["User-Agent"]
        # 12-1 리뷰 L3: 크기·전체 시간 상한
        assert (max_bytes, total_seconds) == (5 * 1024 * 1024, 30)
        title = parse_qs(urlsplit(url).query)["page"][0]
        self.calls.append(title)
        body = self.by_title.get(title, wiki_page(title))
        if isinstance(body, Exception):
            raise body
        return body


def run_wiki(store, api, event=None, now=AT, context=None):
    sleeps = []
    result = info.handler(event or {"mode": "wiki-transfers"}, context, fetch=api, sleep=sleeps.append, store=store,
                          now=now)
    return result, sleeps


def test_wiki_windows_event():
    assert info.parse_event({"mode": "wiki-transfers"}) == ("wiki-transfers", {"windows": None})
    mode, settings = info.parse_event({"mode": "wiki-transfers", "windows": ["2026-06", "2025-06"]})
    assert [w.code for w in settings["windows"]] == ["2026-06", "2025-06"]
    for bad in ([], ["2026-06", "2026-06"], ["2026-07"], "2026-06", [2026]):
        with pytest.raises(ValueError):
            info.parse_event({"mode": "wiki-transfers", "windows": bad})
    with pytest.raises(ValueError, match="does not take teams"):
        info.parse_event({"mode": "wiki-transfers", "teams": [57]})


def test_wiki_auto_outside_the_transfer_window_does_not_call(store):
    api = WikiApi()
    result, _ = run_wiki(store, api)  # 12-02: 여름 창 마감 + 7일이 지났고 겨울 창 전
    assert api.calls == [] and result["status"] == "success" and result["key"] is None
    assert result["skipped"] == {"notInWindow": ["2026-12-02"]}
    assert storage.keys_of(store, "wiki-transfers") == []


def test_wiki_auto_inside_the_window_fetches_that_page_once_a_day(store):
    day = datetime(2027, 1, 10, 3, 0, tzinfo=timezone.utc)
    api = WikiApi()
    result, _ = run_wiki(store, api, now=day)
    assert api.calls == ["List of English football transfers winter 2026–27"]
    assert result["status"] == "success" and result["saved"] == ["2027-01"]
    bundle = storage.load_raw(store, result["key"])
    assert result["key"] == "raw/wiki-transfers/2027-01-10/0300.json"
    assert bundle["pages"][0]["window"] == "2027-01" and bundle["pages"][0]["response"]["parse"]["revid"] == 1300000001
    assert bundle["fetchedAt"] == day.isoformat() and bundle["run"]["requested"] == ["2027-01"]
    # 같은 날 다음 실행(2시간 뒤)은 부르지 않는다
    again, _ = run_wiki(store, api, now=day.replace(hour=5))
    assert again["skipped"] == {"alreadyToday": ["2027-01-10"]} and len(api.calls) == 1
    # 다음 날은 다시 받는다
    run_wiki(store, api, now=day.replace(day=11))
    assert len(api.calls) == 2


def test_wiki_auto_retries_later_the_same_day_after_a_failed_run(store):
    # 리뷰 L6: 실패한 실행도 원본(run.status failed)을 남기지만 '오늘 받음'으로 세지 않는다
    day = datetime(2027, 1, 10, 3, 0, tzinfo=timezone.utc)
    title = "List of English football transfers winter 2026–27"
    api = WikiApi({title: HttpError("u", 503, "busy")})
    first, _ = run_wiki(store, api, now=day)
    assert first["status"] == "failed" and storage.load_raw(store, first["key"])["run"]["status"] == "failed"
    api.by_title = {}
    second, _ = run_wiki(store, api, now=day.replace(hour=5))
    assert second["status"] == "success" and second["saved"] == ["2027-01"] and len(api.calls) == 2
    third, _ = run_wiki(store, api, now=day.replace(hour=7))
    assert third["skipped"] == {"alreadyToday": ["2027-01-10"]} and len(api.calls) == 2


def test_wiki_manual_windows_ignore_the_period_and_space_the_calls(store):
    api = WikiApi()
    result, sleeps = run_wiki(store, api, {"mode": "wiki-transfers", "windows": ["2025-06", "2026-01", "2026-06"]})
    assert api.calls == ["List of English football transfers summer 2025",
                         "List of English football transfers winter 2025–26",
                         "List of English football transfers summer 2026"]
    assert sleeps == [info.WIKI_INTERVAL_SECONDS] * 2 and result["saved"] == ["2025-06", "2026-01", "2026-06"]
    # 수동은 같은 날 원본이 있어도 받는다
    run_wiki(store, api, {"mode": "wiki-transfers", "windows": ["2026-06"]}, now=AT.replace(minute=31))
    assert len(api.calls) == 4


def test_wiki_missing_page_fails_that_window_only(store, caplog):
    missing = {"error": {"code": "missingtitle", "info": "The page you specified doesn't exist."}}
    api = WikiApi({"List of English football transfers winter 2025–26": missing,
                   "List of English football transfers summer 2025": HttpError("u", 503, "busy")})
    with caplog.at_level(logging.INFO):
        result, _ = run_wiki(store, api, {"mode": "wiki-transfers", "windows": ["2025-06", "2026-01", "2026-06"]})
    assert result["status"] == "failed" and result["saved"] == ["2026-06"]
    assert [f["window"] for f in result["failed"]] == ["2025-06", "2026-01"]
    assert "missingtitle" in result["failed"][1]["error"]
    assert [r.levelname for r in caplog.records].count("ERROR") == 1
    bundle = storage.load_raw(store, result["key"])
    assert [p["window"] for p in bundle["pages"]] == ["2026-06"] and bundle["run"]["status"] == "failed"


def test_wiki_too_large_or_too_slow_fails_that_window_only(store):
    # 12-1 리뷰 L3: 상한을 넘은 응답(http가 TooLarge·NetworkError로 멈춤)은 그 창만 실패
    api = WikiApi({"List of English football transfers summer 2025": TooLarge("GET u failed: response is larger"),
                   "List of English football transfers winter 2025–26": NetworkError("GET u failed: took longer")})
    result, _ = run_wiki(store, api, {"mode": "wiki-transfers", "windows": ["2025-06", "2026-01", "2026-06"]})
    assert result["status"] == "failed" and result["saved"] == ["2026-06"]
    assert [f["window"] for f in result["failed"]] == ["2025-06", "2026-01"]
    assert "larger" in result["failed"][0]["error"]


@pytest.mark.parametrize("body", [{"parse": {"title": "x"}}, {"parse": {"wikitext": ""}}, ["no"], {"batchcomplete": True}])
def test_wiki_page_without_wikitext_is_a_failure(store, body):
    api = WikiApi({"List of English football transfers summer 2026": body})
    result, _ = run_wiki(store, api, {"mode": "wiki-transfers", "windows": ["2026-06"]})
    assert result["status"] == "failed" and result["saved"] == []


def test_wiki_short_on_time_saves_what_it_got(store):
    context = LambdaContext(80)
    api = WikiApi()
    result, _ = run_wiki(store, context.timed(api, 10), {"mode": "wiki-transfers",
                                                        "windows": ["2025-06", "2026-01", "2026-06"]}, context=context)
    # 첫 호출 75초 필요(80 → 70), 둘째는 76초가 필요해 멈춘다
    assert result["saved"] == ["2025-06"] and result["skipped"] == {"overTime": ["2026-01", "2026-06"]}
    assert result["status"] == "failed"


# wikidata

SPARQL = json.dumps({"head": {"vars": ["player"]}, "results": {"bindings": [
    {"player": {"type": "uri", "value": "http://www.wikidata.org/entity/Q1"}, "playerLabel": {"type": "literal",
                                                                                             "value": "Ødegaard"}}]}},
                    ensure_ascii=False).encode("utf-8")


class SparqlApi:
    """(url, headers, timeout) → 바이트. by_title[구단 문서 제목]에 예외나 다른 본문."""

    def __init__(self, by_title=None):
        self.calls, self.by_title = [], by_title or {}

    def __call__(self, url, headers, timeout, max_bytes=None, total_seconds=None):
        from urllib.parse import parse_qs, urlsplit
        assert headers == {"User-Agent": wiki.USER_AGENT, "Accept": "application/sparql-results+json"}
        assert timeout == info.WIKIDATA_TIMEOUT_SECONDS
        assert (max_bytes, total_seconds) == (10 * 1024 * 1024, 90)  # 12-1 리뷰 L3: 팀당 크기·전체 시간 상한
        query = parse_qs(urlsplit(url).query)
        assert url.startswith(wiki.WIKIDATA_SPARQL + "?") and query["format"] == ["json"]
        title = next(t for t in teams_mod.WIKIPEDIA_TITLES.values() if f'"{t}"@en' in query["query"][0])
        self.calls.append(title)
        body = self.by_title.get(title, SPARQL)
        if isinstance(body, Exception):
            raise body
        return body


from common import teams as teams_mod  # noqa: E402


def run_wikidata(store, api, event=None, context=None, now=AT):
    sleeps = []
    result = info.handler(event or {"mode": "wikidata"}, context, fetch=api, sleep=sleeps.append, store=store,
                          now=now)
    return result, sleeps


def test_wikidata_query_has_the_agreed_filters():
    q = info.wikidata_query("Brighton & Hove Albion F.C.")
    assert 'schema:name "Brighton & Hove Albion F.C."@en' in q
    assert 'FILTER(?dob >= "1980-01-01T00:00:00Z"^^xsd:dateTime)' in q          # 2차 수정: 출생 1980 이후
    assert 'FILTER(LANG(?playerLabelKo) = "ko")' in q and 'FILTER(LANG(?teamLabelKo) = "ko")' in q  # 한국어 라벨
    assert "FILTER(?rank != wikibase:DeprecatedRank)" in q and "FILTER NOT EXISTS { ?cur pq:P582" in q
    for bad in ('Bad "Title"', "Back\\slash"):
        with pytest.raises(ValueError):
            info.wikidata_query(bad)


def test_wikidata_fetches_each_team_and_keeps_the_text_as_it_is(store):
    api = SparqlApi()
    result, sleeps = run_wikidata(store, api, {"mode": "wikidata", "teams": [57, 397]})
    assert api.calls == ["Arsenal F.C.", "Brighton & Hove Albion F.C."] and sleeps == [info.WIKI_INTERVAL_SECONDS]
    assert result["status"] == "success" and result["saved"] == [57, 397]
    bundle = storage.load_raw(store, result["key"])
    assert result["key"] == "raw/wikidata-careers/2026-12-02/0130.json"
    assert bundle["clubs"]["57"] == SPARQL.decode("utf-8") and bundle["run"]["requested"] == [57, 397]


def test_wikidata_defaults_to_all_twenty_teams(store):
    api = SparqlApi()
    run_wikidata(store, api)
    assert len(api.calls) == 20


def test_wikidata_bad_result_fails_that_team_only(store, caplog):
    api = SparqlApi({"Arsenal F.C.": b"<html>Too Many Requests</html>",
                     "Chelsea F.C.": HttpError("u", 429, "slow down")})
    with caplog.at_level(logging.INFO):
        result, _ = run_wikidata(store, api, {"mode": "wikidata", "teams": [57, 61, 65]})
    assert result["status"] == "failed" and result["saved"] == [65]
    assert [f["team"] for f in result["failed"]] == [57, 61]
    assert [r.levelname for r in caplog.records].count("ERROR") == 1
    assert list(storage.load_raw(store, result["key"])["clubs"]) == ["65"]


def test_wikidata_too_large_fails_that_team_only(store):
    # 12-1 리뷰 L3: 팀당 10MB를 넘은 응답은 그 팀만 실패
    api = SparqlApi({"Arsenal F.C.": TooLarge("GET u failed: response is larger than 10485760 bytes")})
    result, _ = run_wikidata(store, api, {"mode": "wikidata", "teams": [57, 65]})
    assert result["status"] == "failed" and result["saved"] == [65]
    assert result["failed"][0]["team"] == 57 and "larger" in result["failed"][0]["error"]


def test_wikidata_waits_for_the_90_second_call_budget(store):
    # 첫 호출: 0 + 90 + 45 = 135초가 남아야 한다
    api = SparqlApi()
    result, _ = run_wikidata(store, api, {"mode": "wikidata", "teams": [57, 65]}, context=LambdaContext(134))
    assert api.calls == [] and result["skipped"] == {"overTime": [57, 65]} and result["status"] == "failed"
    context = LambdaContext(140)
    result, _ = run_wikidata(store, context.timed(api, 10), {"mode": "wikidata", "teams": [57, 65]}, context=context,
                             now=AT.replace(minute=31))
    assert result["saved"] == [57] and result["skipped"] == {"overTime": [65]}
