"""load-to-rds 3-3a: API-Football 묶음 → apifootball_fixture_id, match_stats, lineups(actual), players.apifootball_id.

픽스처는 실제 원본을 줄인 것: 아스널-코번트리(4-2-3-1 / 4-1-4-1), 헐-맨유(5-4-1 / 4-2-3-1, 'B. Fernandes'식 이름).
FPL 쪽(경기·선수·선발)은 같은 경기의 실제 적재 결과에서 뽑았다.
"""

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from common import api_football as af
from common import storage
from conftest import fixture_json
from load_to_rds import handler as loader
from load_to_rds.base import ParseError

BASE = datetime(2026, 11, 9, 1, 0, tzinfo=timezone.utc)
ARS_COV, HUL_MUN = 560542, 560543
FX_ARS_COV, FX_HUL_MUN = "1557367", "1557368"


def bundle():
    return fixture_json("bundle.json", "api-football")


def fpl():
    return fixture_json("fpl_starters.json", "api-football")


@pytest.fixture
def seeded(query):
    """football-data 경기 + FPL 선수·선발 (3-1·3-2 적재가 끝난 상태)."""
    data = fpl()
    for m in data["matches"]:
        query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, "
              "home_score, away_score) VALUES (:match_id, :season, :matchday, CAST(:kickoff_at AS timestamptz), "
              ":home_team_id, :away_team_id, :status, :home_score, :away_score)",
              **{k: v for k, v in m.items() if k != "apifootball_fixture_id"})
    for p in data["players"]:
        query("INSERT INTO players (player_id, team_id, web_name, first_name, second_name, position, status) "
              "VALUES (:player_id, :team_id, :web_name, :first_name, :second_name, :position, 'a')", **p)
    for s in data["starters"]:
        query("INSERT INTO player_match_stats (player_id, match_id, team_id, started, minutes) "
              "VALUES (:player_id, :match_id, :team_id, true, 90)", **s)
    return data


def load(store, connect, payload, minute=0):
    key = storage.save_raw(store, af.SOURCE, payload, BASE + timedelta(minutes=minute))
    return loader.handler({"source": af.SOURCE, "key": key}, None, store=store, connect=connect)


def lineup(query, match_id, team_id):
    rows = query("SELECT formation, method, hit_count, players FROM lineups WHERE match_id = :m AND team_id = :t "
                 "AND kind = 'actual'", m=match_id, t=team_id)
    return rows[0] if rows else None


def snapshot(query):
    return (query("SELECT match_id, team_id, kind, formation, players, method FROM lineups ORDER BY 1, 2"),
            query("SELECT match_id, home_stats, away_stats, fetched_at FROM match_stats ORDER BY 1"),
            query("SELECT player_id, apifootball_id FROM players ORDER BY 1"),
            query("SELECT match_id, apifootball_fixture_id FROM matches ORDER BY 1"))


def api_lineup(payload, fixture_key, team_index):
    return af.fixture_of(payload["fixtures"][fixture_key])["lineups"][team_index]


def test_loads_fixture_ids_stats_and_lineups_with_full_mapping(seeded, store, connect, query):
    query("UPDATE matches SET home_xg = 1.50, away_xg = 0.40, xg_source = 'football-data-uk'")
    result = load(store, connect, bundle())

    assert (result["upserted"], result["skipped"], result["collector"]) == (2, 0, "collect-match-stats")
    assert result["lineupCheck"] == {"starters": 44, "mapped": 44, "agreeWithFpl": 44, "mappingRate": 1.0,
                                     "newPlayerLinks": 44, "teamLineupsDifferentFromFpl": 0}
    assert result["unmapped"] == [] and result["conflicts"] == []
    assert query("SELECT match_id, apifootball_fixture_id FROM matches ORDER BY 1") == [[ARS_COV, 1557367],
                                                                                       [HUL_MUN, 1557368]]
    # xG는 football-data.co.uk 값 그대로
    assert query("SELECT DISTINCT home_xg::text, xg_source FROM matches") == [["1.50", "football-data-uk"]]
    # 통계는 팀별 [{type, value}] 원본 그대로
    raw_stats = af.fixture_of(bundle()["fixtures"][FX_ARS_COV])["statistics"]
    home_stats, away_stats = query("SELECT home_stats, away_stats FROM match_stats WHERE match_id = :m",
                                   m=ARS_COV)[0]
    assert home_stats == raw_stats[0]["statistics"] and away_stats == raw_stats[1]["statistics"]
    assert {"type": "expected_goals", "value": "1.88"} in home_stats
    assert query("SELECT count(*) FROM players WHERE apifootball_id IS NOT NULL")[0][0] == 44


def test_four_two_three_one_has_five_grid_rows_folded_into_four_lines(seeded, store, connect, query):
    load(store, connect, bundle())
    formation, method, hit_count, slots = lineup(query, ARS_COV, 57)
    assert (formation, method, hit_count) == ("4-2-3-1", "api-football", None)
    # backend Lineup.Slot이 읽는 키만 (grid 같은 다른 키가 있으면 backend가 읽지 못한다)
    assert all(set(s) == {"player_id", "line", "order", "badge"} for s in slots)
    assert [s["line"] for s in slots] == ["GKP"] + ["DEF"] * 4 + ["MID"] * 5 + ["FWD"]
    # MID 5명 = grid 3행 2명(왼→오) + 4행 3명(왼→오)
    api = {p["player"]["grid"]: p["player"]["id"] for p in api_lineup(bundle(), FX_ARS_COV, 0)["startXI"]}
    by_api = {r[1]: r[0] for r in query("SELECT player_id, apifootball_id FROM players")}
    mids = [s["player_id"] for s in slots if s["line"] == "MID"]
    assert mids == [by_api[api[g]] for g in ("3:1", "3:2", "4:1", "4:2", "4:3")]
    assert [s["order"] for s in slots if s["line"] == "MID"] == [1, 2, 3, 4, 5]
    assert lineup(query, HUL_MUN, 322)[0] == "5-4-1"


def test_abbreviated_and_accented_names_map(seeded, store, connect, query):
    load(store, connect, bundle())
    names = dict(query("SELECT apifootball_id, web_name FROM players WHERE apifootball_id IS NOT NULL"))
    api = {p["player"]["name"]: p["player"]["id"]
           for i in (0, 1) for p in api_lineup(bundle(), FX_HUL_MUN, i)["startXI"]}
    api.update({p["player"]["name"]: p["player"]["id"] for p in api_lineup(bundle(), FX_ARS_COV, 0)["startXI"]})
    assert names[api["H. Maguire"]] == "Maguire"
    assert names[api["Martin Ødegaard"]] == "Ødegaard"
    assert names[api["Gabriel Magalhães"]] == "Gabriel"


def test_unmapped_starter_is_kept_with_null_player_and_reported(seeded, store, connect, query):
    # FPL 기록에서 Saka의 선발을 지우면 그 경기 후보에 없어 매핑하지 못한다
    saka = next(p["player_id"] for p in seeded["players"] if p["web_name"] == "Saka")
    query("DELETE FROM player_match_stats WHERE player_id = :p", p=saka)
    result = load(store, connect, bundle())

    assert [u["name"] for u in result["unmapped"]] == ["Bukayo Saka"]
    check = result["lineupCheck"]
    assert (check["mapped"], check["agreeWithFpl"], check["teamLineupsDifferentFromFpl"]) == (43, 43, 1)
    assert result["differences"] == [{"fixture": 1557367, "teamId": 57, "agree": 10, "starters": 11,
                                      "fplStarters": 10}]
    slots = lineup(query, ARS_COV, 57)[3]
    assert len(slots) == 11 and sum(s["player_id"] is None for s in slots) == 1


def test_known_link_is_reused_even_outside_fpl_starters(seeded, store, connect, query):
    load(store, connect, bundle())
    saka = next(p["player_id"] for p in seeded["players"] if p["web_name"] == "Saka")
    query("DELETE FROM player_match_stats WHERE player_id = :p", p=saka)  # FPL은 선발이 아니라고 함
    result = load(store, connect, bundle(), minute=1)
    assert result["unmapped"] == []
    assert result["lineupCheck"]["mapped"] == 44 and result["lineupCheck"]["agreeWithFpl"] == 43
    assert saka in [s["player_id"] for s in lineup(query, ARS_COV, 57)[3]]


def test_conflicting_link_is_not_saved(seeded, store, connect, query):
    # FPL Saka가 이미 다른 API 선수(999999)와 이어져 있으면, API의 Bukayo Saka는 이름이 맞아도 붙이지 않는다
    saka = next(p["player_id"] for p in seeded["players"] if p["web_name"] == "Saka")
    query("UPDATE players SET apifootball_id = 999999 WHERE player_id = :p", p=saka)
    result = load(store, connect, bundle())

    api_saka = next(p["player"]["id"] for p in api_lineup(bundle(), FX_ARS_COV, 0)["startXI"]
                    if p["player"]["name"] == "Bukayo Saka")
    assert result["conflicts"] == [{"apiFootballId": api_saka, "name": "Bukayo Saka", "fplPlayerId": saka,
                                    "fixture": 1557367}]
    assert query("SELECT apifootball_id FROM players WHERE player_id = :p", p=saka)[0][0] == 999999
    assert query("SELECT count(*) FROM players WHERE apifootball_id = :a", a=api_saka)[0][0] == 0
    assert sum(s["player_id"] is None for s in lineup(query, ARS_COV, 57)[3]) == 1


def test_unfinished_unknown_team_and_missing_match_are_skipped(seeded, store, connect, query):
    payload = bundle()
    af.fixture_of(payload["fixtures"][FX_ARS_COV])["fixture"]["status"]["short"] = "2H"
    result = load(store, connect, payload)
    assert (result["upserted"], result["skippedBy"]) == (1, {"notFinished": 1})

    payload = bundle()
    af.fixture_of(payload["fixtures"][FX_HUL_MUN])["teams"]["home"]["id"] = 424242
    query("DELETE FROM lineups")
    query("DELETE FROM player_match_stats WHERE match_id = :m", m=ARS_COV)
    query("DELETE FROM match_stats WHERE match_id = :m", m=ARS_COV)
    query("UPDATE matches SET apifootball_fixture_id = NULL")
    query("DELETE FROM matches WHERE match_id = :m", m=ARS_COV)
    result = load(store, connect, payload, minute=1)
    assert (result["upserted"], result["skippedBy"]) == (0, {"unknownTeam": 1, "matchNotFound": 1})


def test_loading_twice_is_idempotent(seeded, store, connect, query):
    load(store, connect, bundle())
    first = snapshot(query)
    second = load(store, connect, bundle(), minute=1)
    assert snapshot(query) == first
    assert second["lineupCheck"]["newPlayerLinks"] == 0 and second["lineupCheck"]["mapped"] == 44


@pytest.mark.parametrize("break_it", [
    lambda f: f["lineups"][0]["startXI"][3]["player"].__setitem__("pos", "X"),
    lambda f: f["lineups"][1]["startXI"][0]["player"].__setitem__("grid", "left"),
    lambda f: f.pop("teams"),
    lambda f: f["statistics"][0].__setitem__("statistics", {"Shots": 3}),
])
def test_parse_failure_keeps_db(seeded, store, connect, query, break_it):
    load(store, connect, bundle())
    before = snapshot(query)
    payload = bundle()
    break_it(af.fixture_of(payload["fixtures"][FX_HUL_MUN]))
    with pytest.raises(ParseError):
        load(store, connect, payload, minute=1)
    assert snapshot(query) == before
    assert query("SELECT status FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0][0] == "failed"


def test_fetched_at_comes_from_the_bundle_or_the_key(seeded, store, connect, query):
    load(store, connect, bundle())
    expected = datetime.fromisoformat(bundle()["fetchedAt"][FX_ARS_COV])
    assert query("SELECT fetched_at FROM match_stats WHERE match_id = :m", m=ARS_COV)[0][0] == expected
    payload = bundle()
    del payload["fetchedAt"]
    query("DELETE FROM match_stats")
    load(store, connect, payload, minute=7)  # 수집 함수 묶음처럼 fetchedAt이 없으면 저장 시각(키)
    assert query("SELECT fetched_at FROM match_stats WHERE match_id = :m", m=ARS_COV)[0][0] == \
        BASE + timedelta(minutes=7)


def test_bundle_without_fpl_data_still_stores_lineups_unmapped(store, connect, query):
    # FPL 기록이 아직 없으면 후보가 없어 모두 null로 남고 건수가 보인다 (적재 순서를 알려 준다)
    data = fpl()
    for m in data["matches"]:
        query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status) "
              "VALUES (:match_id, :season, :matchday, CAST(:kickoff_at AS timestamptz), :home_team_id, "
              ":away_team_id, :status)", **{k: m[k] for k in ("match_id", "season", "matchday", "kickoff_at",
                                                              "home_team_id", "away_team_id", "status")})
    result = load(store, connect, bundle())
    assert result["upserted"] == 2 and result["lineupCheck"]["mapped"] == 0
    assert len(result["unmapped"]) == 44
    assert json.dumps(lineup(query, ARS_COV, 57)[3]).count('"player_id": null') == 11


def test_match_starters_leftover_pair_and_ambiguity():
    from load_to_rds.api_football import Starter, match_starters

    players = {1: {"first_name": "Tymur", "second_name": "Tutierov", "web_name": "Tutierov", "position": "MID"},
               2: {"first_name": "Jordan", "second_name": "Henderson", "web_name": "Henderson", "position": "MID"},
               3: {"first_name": "Dean", "second_name": "Henderson", "web_name": "Henderson", "position": "GKP"}}
    starters = [Starter(10, "Timur Tuterov", "F", "4:1", 0), Starter(20, "J. Henderson", "M", "3:1", 1),
                Starter(30, "D. Henderson", "G", "1:1", 2)]
    # 같은 성 두 명은 포지션으로 가르고, 이름이 다른 마지막 한 쌍은 '남은 후보 하나씩'으로 짓는다
    assert match_starters(starters, {1, 2, 3}, players) == {20: 2, 30: 3, 10: 1}
    # 포지션도 같으면 짓지 않는다
    players[3]["position"] = "MID"
    starters[2] = Starter(30, "D. Henderson", "M", "3:2", 2)
    assert match_starters(starters, {1, 2, 3}, players) == {}
