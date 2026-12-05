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
from load_to_rds import player_ratings
from load_to_rds.base import LoadResult, ParseError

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


def lineup(query, match_id, team_id, kind="actual"):
    rows = query("SELECT formation, method, hit_count, players FROM lineups WHERE match_id = :m AND team_id = :t "
                 "AND kind = :k", m=match_id, t=team_id, k=kind)
    return rows[0] if rows else None


def snapshot(query):
    return (query("SELECT match_id, team_id, kind, formation, players, method FROM lineups ORDER BY 1, 2, 3"),
            query("SELECT match_id, home_stats, away_stats, fetched_at FROM match_stats ORDER BY 1"),
            query("SELECT player_id, apifootball_id FROM players ORDER BY 1"),
            query("SELECT match_id, apifootball_fixture_id FROM matches ORDER BY 1"))


def as_saved(snap):
    """다시 적재하면 처음 strong으로 찾아 저장한 짝은 mapped_by가 saved가 된다. 그 차이만 지운 snapshot."""
    lineups = [[*row[:4], [{**s, "mapped_by": "saved" if s["mapped_by"] == "strong" else s["mapped_by"]}
                           for s in row[4]], *row[5:]] for row in snap[0]]
    return (lineups, *snap[1:])


def api_lineup(payload, fixture_key, team_index):
    return af.fixture_of(payload["fixtures"][fixture_key])["lineups"][team_index]


def test_loads_fixture_ids_stats_and_lineups_with_full_mapping(seeded, store, connect, query):
    query("UPDATE matches SET home_xg = 1.50, away_xg = 0.40, xg_source = 'football-data-uk'")
    result = load(store, connect, bundle())

    assert (result["upserted"], result["skipped"], result["collector"]) == (2, 0, "collect-match-stats")
    # Gabriel Magalhães(FPL 'Gabriel dos Santos Magalhães')는 마지막 단어 일치 = weak라 라인업에만 쓰고 저장하지 않는다
    assert result["lineupCheck"] == {"starters": 44, "mapped": 44, "agreeWithFpl": 44, "mappingRate": 1.0,
                                     "newPlayerLinks": 43, "teamLineupsDifferentFromFpl": 0, "byStage": {
                                         "saved": {"mapped": 0, "agreeWithFpl": 0},
                                         "strong": {"mapped": 43, "agreeWithFpl": 43},
                                         "weak": {"mapped": 1, "agreeWithFpl": 1},
                                         "leftover": {"mapped": 0, "agreeWithFpl": 0}}}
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
    assert query("SELECT count(*) FROM players WHERE apifootball_id IS NOT NULL")[0][0] == 43


def test_four_two_three_one_has_five_grid_rows_folded_into_four_lines(seeded, store, connect, query):
    load(store, connect, bundle())
    formation, method, hit_count, slots = lineup(query, ARS_COV, 57)
    assert (formation, method, hit_count) == ("4-2-3-1", "api-football", None)
    # backend Lineup.Slot 형식 + 경기장 위치 grid (3-3b) + 매핑 흔적 (리뷰 반영 ②, backend는 무시)
    assert all(set(s) == {"player_id", "line", "order", "badge", "grid", "apifootball_id", "apifootball_name",
                          "mapped_by"} for s in slots)
    assert [s["line"] for s in slots] == ["GKP"] + ["DEF"] * 4 + ["MID"] * 5 + ["FWD"]
    # MID 5명 = grid 3행 2명(왼→오) + 4행 3명(왼→오)
    api = {p["player"]["grid"]: p["player"]["id"] for p in api_lineup(bundle(), FX_ARS_COV, 0)["startXI"]}
    by_api = {r[1]: r[0] for r in query("SELECT player_id, apifootball_id FROM players")}
    mids = [s for s in slots if s["line"] == "MID"]
    assert [s["grid"] for s in mids] == ["3:1", "3:2", "4:1", "4:2", "4:3"]
    assert [s["player_id"] for s in mids] == [by_api[api[s["grid"]]] for s in mids]
    assert [s["order"] for s in mids] == [1, 2, 3, 4, 5]
    assert [s["grid"] for s in slots if s["line"] != "MID"] == ["1:1", "2:1", "2:2", "2:3", "2:4", "5:1"]
    assert lineup(query, HUL_MUN, 322)[0] == "5-4-1"


def test_abbreviated_and_accented_names_map(seeded, store, connect, query):
    load(store, connect, bundle())
    names = dict(query("SELECT apifootball_id, web_name FROM players WHERE apifootball_id IS NOT NULL"))
    api = {p["player"]["name"]: p["player"]["id"]
           for i in (0, 1) for p in api_lineup(bundle(), FX_HUL_MUN, i)["startXI"]}
    api.update({p["player"]["name"]: p["player"]["id"] for p in api_lineup(bundle(), FX_ARS_COV, 0)["startXI"]})
    assert names[api["H. Maguire"]] == "Maguire"
    assert names[api["Martin Ødegaard"]] == "Ødegaard"
    # weak 짝은 저장하지 않지만 라인업에는 들어간다
    assert api["Gabriel Magalhães"] not in names
    gabriel = next(p["player_id"] for p in seeded["players"] if p["web_name"] == "Gabriel")
    assert gabriel in [s["player_id"] for s in lineup(query, ARS_COV, 57)[3]]


def test_weak_pair_is_found_again_on_every_load_but_never_saved(seeded, store, connect, query):
    load(store, connect, bundle())
    second = load(store, connect, bundle(), minute=1)
    stages = second["lineupCheck"]["byStage"]
    assert (stages["saved"]["mapped"], stages["weak"]["mapped"], second["lineupCheck"]["newPlayerLinks"]) == (43, 1, 0)
    gabriel = next(p["player_id"] for p in seeded["players"] if p["web_name"] == "Gabriel")
    assert query("SELECT apifootball_id FROM players WHERE player_id = :p", p=gabriel)[0][0] is None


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
    # 못 찾은 자리에도 API 선수 이름·ID가 남는다
    missing = next(s for s in slots if s["player_id"] is None)
    assert (missing["apifootball_name"], missing["mapped_by"]) == ("Bukayo Saka", None)
    assert missing["apifootball_id"] == result["unmapped"][0]["apiFootballId"]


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
    assert result["status"] == "success"  # 아직 안 끝난 경기는 예상된 건너뛰기

    payload = bundle()
    af.fixture_of(payload["fixtures"][FX_HUL_MUN])["teams"]["home"]["id"] = 424242
    query("DELETE FROM lineups")
    query("DELETE FROM player_match_stats WHERE match_id = :m", m=ARS_COV)
    query("DELETE FROM match_stats WHERE match_id = :m", m=ARS_COV)
    query("UPDATE matches SET apifootball_fixture_id = NULL")
    query("DELETE FROM matches WHERE match_id = :m", m=ARS_COV)
    result = load(store, connect, payload, minute=1)
    assert (result["upserted"], result["skippedBy"]) == (0, {"unknownTeam": 1, "matchNotFound": 1})


def test_slots_keep_the_mapping_stage(seeded, store, connect, query):
    load(store, connect, bundle())
    stages = [s["mapped_by"] for t in (57, 1076) for s in lineup(query, ARS_COV, t)[3]]
    assert stages.count("weak") == 1 and stages.count("strong") == 21  # Gabriel Magalhães만 weak
    second = load(store, connect, bundle(), minute=1)
    assert second["lineupCheck"]["byStage"]["saved"]["mapped"] == 43
    assert {s["mapped_by"] for s in lineup(query, ARS_COV, 57)[3]} == {"saved", "weak"}


def test_reload_keeps_hit_count_and_sets_badge_from_this_load(seeded, store, connect, query):
    load(store, connect, bundle())
    # hit_count는 예상 선발 계산 쪽이 쓴다. badge는 지금 아무도 채우지 않으므로 이 적재가 정하는 값(null)이다
    query("UPDATE lineups SET hit_count = 9, players = jsonb_set(players, '{0,badge}', '\"doubtful\"') "
          "WHERE match_id = :m AND team_id = 57", m=ARS_COV)
    load(store, connect, bundle(), minute=1)
    _, _, hit_count, slots = lineup(query, ARS_COV, 57)
    assert hit_count == 9
    assert all(s["badge"] is None for s in slots)


def shifted(payload, delta):
    """경기별 fetchedAt을 delta만큼 옮긴 묶음."""
    payload["fetchedAt"] = {k: (datetime.fromisoformat(v) + delta).isoformat() for k, v in payload["fetchedAt"].items()}
    return payload


def test_an_older_bundle_does_not_overwrite_newer_stats_or_lineups(seeded, store, connect, query):
    load(store, connect, bundle())
    before = snapshot(query)
    older = shifted(bundle(), timedelta(days=-1))
    for envelope in older["fixtures"].values():
        f = af.fixture_of(envelope)
        f["lineups"][0]["formation"] = "3-5-2"
        f["statistics"][0]["statistics"] = [{"type": "Shots on Goal", "value": 99}]
    result = load(store, connect, older, minute=1)
    assert (result["upserted"], result["skippedBy"], result["status"]) == (0, {"olderThanStored": 2}, "success")
    assert result["stale"] == {"stats": 2, "lineups": 4}
    assert snapshot(query) == before
    # 더 새 묶음은 덮는다. lineups.fetched_at에 그 경기를 받은 시각이 남는다
    newer = shifted(bundle(), timedelta(hours=1))
    af.fixture_of(newer["fixtures"][FX_ARS_COV])["lineups"][0]["formation"] = "3-4-3"
    result = load(store, connect, newer, minute=2)
    assert (result["upserted"], result["stale"]) == (2, {"stats": 0, "lineups": 0})
    assert lineup(query, ARS_COV, 57)[0] == "3-4-3"
    assert query("SELECT fetched_at FROM lineups WHERE match_id = :m AND team_id = 57 AND kind = 'actual'",
                 m=ARS_COV)[0][0] == datetime.fromisoformat(newer["fetchedAt"][FX_ARS_COV])


def test_a_bundle_with_the_same_fetched_at_overwrites_stats_and_lineups(seeded, store, connect, query):
    # '같거나 새 원본만 덮는다': 받은 시각이 같은 원본(같은 묶음 재적재, 같은 시각에 받은 다른 묶음)은 덮는다.
    # 리뷰 변형 실험에서 match_stats 조건을 '<'로 바꿔도 테스트가 잡지 못했다
    load(store, connect, bundle())
    same = bundle()
    f = af.fixture_of(same["fixtures"][FX_ARS_COV])
    f["statistics"][0]["statistics"] = [{"type": "Shots on Goal", "value": 99}]
    f["lineups"][0]["formation"] = "3-5-2"
    result = load(store, connect, same, minute=1)
    assert result["stale"] == {"stats": 0, "lineups": 0} and "olderThanStored" not in result["skippedBy"]
    home_stats, away_stats = query("SELECT home_stats, away_stats FROM match_stats WHERE match_id = :m", m=ARS_COV)[0]
    assert [{"type": "Shots on Goal", "value": 99}] in (home_stats, away_stats)
    assert lineup(query, ARS_COV, 57)[0] == "3-5-2"


def test_lineups_without_fetched_at_are_overwritten(seeded, store, connect, query):
    # V7 전에 적재한 행(fetched_at NULL)은 시각을 모르므로 오래된 묶음이라도 덮는다. 통계는 시각이 있어 막힌다
    load(store, connect, bundle())
    query("UPDATE lineups SET fetched_at = NULL, formation = 'old'")
    result = load(store, connect, shifted(bundle(), timedelta(days=-1)), minute=1)
    assert (result["upserted"], result["stale"]) == (2, {"stats": 2, "lineups": 0})
    assert lineup(query, ARS_COV, 57)[0] == "4-2-3-1"


def test_loading_twice_is_idempotent(seeded, store, connect, query):
    load(store, connect, bundle())
    first = snapshot(query)
    second = load(store, connect, bundle(), minute=1)
    assert snapshot(query) == as_saved(first)
    assert second["lineupCheck"]["newPlayerLinks"] == 0 and second["lineupCheck"]["mapped"] == 44


@pytest.mark.parametrize("break_it", [
    lambda f: f.pop("teams"),
    lambda f: f["statistics"][0].__setitem__("statistics", {"Shots": 3}),
    lambda f: f["lineups"][0].__setitem__("startXI", None),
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


def test_odd_starter_values_skip_that_starter_only(seeded, store, connect, query):
    payload = bundle()
    f = af.fixture_of(payload["fixtures"][FX_HUL_MUN])
    f["lineups"][0]["startXI"][3]["player"]["pos"] = None     # 그 선수만 슬롯에서 뺀다
    f["lineups"][0]["startXI"][4]["player"]["pos"] = "X"
    f["lineups"][1]["startXI"][0]["player"]["grid"] = "left"  # 슬롯은 두고 grid만 null
    result = load(store, connect, payload)
    assert (result["upserted"], result["skipped"]) == (2, 0)
    assert result["warnings"] == {"noPosition": 1, "unknownPosition": 1, "badGrid": 1}
    assert len(lineup(query, HUL_MUN, 322)[3]) == 9
    away = lineup(query, HUL_MUN, 66)[3]
    assert len(away) == 11 and sum(s["grid"] is None for s in away) == 1


def test_missing_statistics_is_a_warning_not_a_skip(seeded, store, connect, query):
    payload = bundle()
    af.fixture_of(payload["fixtures"][FX_ARS_COV])["statistics"] = []
    result = load(store, connect, payload)
    # 경기(fixture ID·라인업)는 넣었으므로 upserted에만 세고, 빠진 통계는 warnings에
    assert (result["upserted"], result["skipped"], result["skippedBy"]) == (2, 0, {})
    assert result["warnings"] == {"noStatistics": 1}
    assert query("SELECT match_id FROM match_stats") == [[HUL_MUN]]


def test_bundle_goes_only_to_the_match_of_its_season(seeded, store, connect, query):
    # 같은 아스널-코번트리가 2025 시즌에도 있으면 league.season(2026)의 경기에만 붙는다
    twin = ARS_COV + 9000000
    query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status) "
          "VALUES (:m, 2025, 1, '2025-08-21T19:00:00Z', 57, 1076, 'FINISHED')", m=twin)
    result = load(store, connect, bundle())
    assert result["upserted"] == 2
    assert query("SELECT match_id, apifootball_fixture_id FROM matches WHERE match_id IN (:a, :t) ORDER BY 1",
                 a=ARS_COV, t=twin) == [[ARS_COV, 1557367], [twin, None]]
    assert query("SELECT count(*) FROM lineups WHERE match_id = :t", t=twin) == [[0]]
    assert query("SELECT count(*) FROM match_stats WHERE match_id = :t", t=twin) == [[0]]


def collector_run(status, **extra):
    """수집 함수가 묶음에 남기는 run (common/api_football.py 맨 위)."""
    return {"collector": "collect-match-stats", "status": status, "calls": 3, "quota": None, "failed": [],
            "failedDates": [], "stoppedBy": None, "skipped": {}, **extra}


def last_run_row(query):
    return query("SELECT source, status, item_count, error, details FROM collection_runs ORDER BY run_id DESC "
                 "LIMIT 1")[0]


def test_clean_load_with_a_successful_collector_run_is_success(seeded, store, connect, query):
    payload = bundle()
    payload["run"] = collector_run("success")
    result = load(store, connect, payload)
    assert result["status"] == "success"
    source, status, count, error, details = last_run_row(query)
    assert (source, status, count, error) == ("collect-match-stats", "success", 2, None)
    assert details == {"key": result["key"], "skippedBy": {}, "warnings": {},
                       "collectorRun": {"status": "success", "calls": 3, "failed": 0, "failedDates": 0,
                                        "stoppedBy": None, "skipped": {}},
                       # V17 선수 평점: 이 축소 원본에는 players[]가 없다(쓰지 않고 수만 남긴다, status는 그대로)
                       "ratingCheck": {**player_ratings.empty_check(), "issues": {"noPlayers": 2}}}


def test_failed_collector_run_with_some_fixtures_is_partial(seeded, store, connect, query):
    payload = bundle()
    payload["run"] = collector_run("failed", failed=[{"id": 1557999, "error": "HTTP 500",
                                                      "at": "2026-11-09T00:00:00Z"}])
    result = load(store, connect, payload)
    assert (result["status"], result["upserted"]) == ("partial", 2)  # 받은 경기는 넣는다
    _, status, count, error, details = last_run_row(query)
    assert (status, count) == ("partial", 2) and "collector run failed: failed calls 1" in error
    assert details["collectorRun"]["failed"] == 1


def test_partial_collector_run_makes_the_load_partial(seeded, store, connect, query):
    # 수집 함수가 일부만 못 했다고 남긴 실행(늦은 재수집 실패 등): 받은 것은 넣고 partial, error는 수집 함수의 한 줄
    payload = bundle()
    payload["run"] = collector_run("partial", failed=[{"id": 1557999, "error": "HTTP 500", "at": "2026-11-09T00:00:00Z"}],
                                   problem="late re-fetch failed: [1557999]")
    result = load(store, connect, payload)
    assert (result["status"], result["upserted"]) == ("partial", 2)
    _, status, count, error, details = last_run_row(query)
    assert (status, count, error) == ("partial", 2, "collector run partial: late re-fetch failed: [1557999]")
    assert details["collectorRun"]["problem"] == "late re-fetch failed: [1557999]"


def test_partial_collector_run_without_a_problem_line_or_rows():
    run = collector_run("partial", failed=[{"id": 1, "error": "e"}])
    assert loader.collector_partial(loader._collector_summary(run)) == "collector run partial: failed calls 1"
    assert loader.collector_partial(loader._collector_summary(collector_run("partial"))) == (
        "collector run partial: no reason recorded")
    # partial 실행은 넣은 것이 없어도 failed가 아니다 (실패는 수집 함수가 failed로 남긴다)
    empty = LoadResult(0)
    assert loader.run_status(empty, run, loader.EXPECTED_SKIPS)[0] == "partial"
    assert loader.run_status(empty, collector_run("failed", problem="x"), loader.EXPECTED_SKIPS) == (
        "failed", "collector run failed: x")


def test_run_only_bundle_of_a_failed_collector_is_a_failed_run(seeded, store, connect, query):
    # 받은 것이 없어도 수집 함수는 run만 담은 묶음을 저장한다 → 적재 쪽은 failed로 남긴다
    payload = {"fixtures": {}, "run": collector_run("failed", stoppedBy="fixture 1: {'requests': 'limit'}",
                                                   skipped={"afterStop": [1, 2, 3]})}
    result = load(store, connect, payload)
    assert (result["status"], result["upserted"]) == ("failed", 0)
    _, status, count, error, details = last_run_row(query)
    assert (status, count) == ("failed", 0)
    # error는 failed를 만든 이유만(멈춘 오류), 모든 건너뜀 건수는 details에
    assert error == "collector run failed: stopped by fixture 1: {'requests': 'limit'}"
    assert details["collectorRun"]["skipped"] == {"afterStop": 3}


BACKFILL_INFO = {"days": 7, "footballDataKey": "raw/football-data-matches/2026-11-09/0000.json",
                 "footballDataAgeHours": 1.0, "targets": 1, "stored": [], "fetching": [], "estimateCalls": 1,
                 "found": [], "missing": [], "problems": []}
ESTIMATE = {"1557477": {"id": 1557477, "status": "FT", "kickoff": "2026-11-21T15:00:00+00:00", "home": 50,
                        "away": 49, "round": 12}}


def test_bundle_with_backfill_estimates_loads_as_before(seeded, store, connect, query):
    # 7일 백필이 더한 estimates·backfill 필드는 적재가 읽지 않는다
    payload = bundle()
    payload.update(run=collector_run("success", skipped={"estimateOther": [1557477]}), estimates=ESTIMATE,
                   backfill=BACKFILL_INFO)
    result = load(store, connect, payload)
    assert (result["status"], result["upserted"]) == ("success", 2)


def test_estimates_only_bundle_is_a_successful_empty_load(seeded, store, connect, query):
    # 추정으로 다른 경기만 알게 된 실행도 다음 실행을 위해 묶음을 남긴다(fixtures 비어 있음)
    payload = {"fixtures": {}, "fetchedAt": {}, "incomplete": {}, "dateQueries": {},
               "run": collector_run("success", skipped={"estimateOther": [1557477]}), "estimates": ESTIMATE,
               "backfill": BACKFILL_INFO}
    result = load(store, connect, payload)
    assert (result["status"], result["upserted"]) == ("success", 0)
    assert last_run_row(query)[1] == "success"


def test_failed_run_records_why_the_collector_failed(seeded, store, connect, query):
    # 리뷰 재현: 백필 문제만으로 failed가 된 실행은 error가 'failed calls 0 … skipped {}'라 이유를 알 수 없었다
    backfill = {**BACKFILL_INFO,
                "problems": [{"reason": "noFootballData"}, {"reason": "expiresSoon", "match": 1, "missing": "x"}],
                "missing": [{"match": 1, "reason": "fetchGaveUp", "recover": "--set fixtureIds=[1] --set refetch=true"},
                            {"match": 2, "reason": "estimateOverLimit"}]}  # 실패 이유가 아닌 것은 세지 않는다
    payload = {"fixtures": {}, "backfill": backfill,
               "run": collector_run("failed", skipped={"overTime": [5, 6], "alreadyStored": [7]})}
    result = load(store, connect, payload)
    assert result["status"] == "failed"
    _, status, _, error, details = last_run_row(query)
    assert error == ("collector run failed: over time {'overTime': 2}, backfill problems {'noFootballData': 1, "
                     "'expiresSoon': 1}, backfill missing {'fetchGaveUp': 1}")
    assert details["collectorRun"]["backfill"] == {"problems": {"noFootballData": 1, "expiresSoon": 1},
                                                   "missing": {"fetchGaveUp": 1}}


def test_collector_failure_reason_is_short_even_with_many_reasons():
    run = collector_run("failed", stoppedBy="x" * 5000, failed=[{"id": i, "error": "e"} for i in range(500)],
                        skipped={f"reason{i}OverTime": [1] for i in range(300)})
    backfill = {"problems": [{"reason": f"p{i}"} for i in range(300)], "missing": []}
    summary = loader._collector_summary(run, backfill)
    text = loader.collector_failure(summary)
    assert text.startswith("collector run failed: failed calls 500, stopped by " + "x" * 120 + ",")
    assert len(text) == loader.MAX_COLLECTOR_REASON_LENGTH


def test_failed_run_without_a_recorded_reason_says_so():
    assert loader.collector_failure(loader._collector_summary(collector_run("failed"))) == (
        "collector run failed: no reason recorded")


def test_mapping_warnings_stay_in_details_but_missing_data_makes_it_partial(seeded, store, connect, query):
    # 공식 선발: Saka가 스쿼드에 없고(unmapped), Ødegaard는 다른 API 선수와 이어져 있다(conflict) → 매핑 품질만 → success
    by_name = {p["web_name"]: p["player_id"] for p in seeded["players"]}
    query("UPDATE players SET status = 'u' WHERE player_id = :p", p=by_name["Saka"])
    query("UPDATE players SET apifootball_id = 999999 WHERE player_id = :p", p=by_name["Ødegaard"])
    result = load_official(store, connect, official())
    assert (result["status"], result["warnings"]) == ("success", {"unmappedStarters": 1, "linkConflicts": 1})
    # 선발에서 선수 하나가 빠지면(pos 없음) 데이터가 빠진 것 → partial, error에는 그 경고만 적는다
    payload = bundle()
    api_lineup(payload, FX_HUL_MUN, 0)["startXI"][3]["player"]["pos"] = None
    result = load(store, connect, payload)
    assert result["status"] == "partial"
    _, status, _, error, details = last_run_row(query)
    assert (status, error) == ("partial", "warnings {'noPosition': 1}")
    assert details["warnings"] == result["warnings"]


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
    # 조용히 비지 않게 경고와 details에 남는다. 매핑 품질 경고라 status는 success (데이터는 다 들어갔다)
    assert result["warnings"] == {"noFplStarters": 4, "unmappedStarters": 44}
    assert query("SELECT status, error, details -> 'warnings' FROM collection_runs") == [
        ["success", None, {"noFplStarters": 4, "unmappedStarters": 44}]]
    assert json.dumps(lineup(query, ARS_COV, 57)[3]).count('"player_id": null') == 11


def test_match_starters_leftover_pair_and_ambiguity():
    from load_to_rds.api_football import Starter, match_starters

    players = {1: {"first_name": "Tymur", "second_name": "Tutierov", "web_name": "Tutierov", "position": "MID"},
               2: {"first_name": "Jordan", "second_name": "Henderson", "web_name": "Henderson", "position": "MID"},
               3: {"first_name": "Dean", "second_name": "Henderson", "web_name": "Henderson", "position": "GKP"}}
    starters = [Starter(10, "Timur Tuterov", "F", "4:1", 0), Starter(20, "J. Henderson", "M", "3:1", 1),
                Starter(30, "D. Henderson", "G", "1:1", 2)]
    # 같은 성 두 명은 포지션으로 가르고(이니셜도 맞아 strong), 이름이 다른 마지막 한 쌍은 '남은 후보 하나씩'(leftover)
    assert match_starters(starters, {1, 2, 3}, players) == {20: (2, "strong"), 30: (3, "strong"), 10: (1, "leftover")}
    # 포지션도 같으면 짓지 않는다
    players[3]["position"] = "MID"
    starters[2] = Starter(30, "D. Henderson", "M", "3:2", 2)
    assert match_starters(starters, {1, 2, 3}, players) == {}


# 3-3b: 킥오프 전 공식 선발 (api-football-lineups, collect-lineups)

def official(*fixture_keys, status="NS"):
    """경기 후 원본을 킥오프 전 응답 모양으로 바꾼 것 (11-09 실제 호출: 킥오프 전에도 lineups 모양은 같다)."""
    payload = bundle()
    fixtures = {}
    for k in fixture_keys or (FX_ARS_COV,):
        envelope = payload["fixtures"][k]
        f = af.fixture_of(envelope)
        f["fixture"]["status"] = {"long": "Not Started", "short": status, "elapsed": None, "extra": None}
        f["goals"] = {"home": None, "away": None}
        f["statistics"] = []
        fixtures[k] = envelope
    return {"fixtures": fixtures, "fetchedAt": {k: "2026-08-21T18:10:00+00:00" for k in fixtures},
            "dateQueries": {}, "dateQueriedAt": {}, "fixtureUpdates": {}}


def load_official(store, connect, payload, minute=0):
    key = storage.save_raw(store, af.LINEUPS_SOURCE, payload, BASE + timedelta(minutes=minute))
    return loader.handler({"source": af.LINEUPS_SOURCE, "key": key}, None, store=store, connect=connect)


def test_official_lineup_maps_the_squad_by_name_and_keeps_grid(seeded, store, connect, query):
    result = load_official(store, connect, official())

    assert (result["upserted"], result["skipped"], result["collector"]) == (1, 0, "collect-lineups")
    assert result["lineupCheck"] == {"starters": 22, "mapped": 22, "mappingRate": 1.0, "newPlayerLinks": 21,
                                     "byStage": {"saved": {"mapped": 0}, "strong": {"mapped": 21},
                                                 "weak": {"mapped": 1}, "leftover": {"mapped": 0}}}
    formation, method, hit_count, slots = lineup(query, ARS_COV, 57, "official")
    assert (formation, method, hit_count) == ("4-2-3-1", "api-football", None)
    assert [s["grid"] for s in slots] == ["1:1", "2:1", "2:2", "2:3", "2:4", "3:1", "3:2", "4:1", "4:2", "4:3",
                                          "5:1"]
    assert lineup(query, ARS_COV, 1076, "official")[0] == "4-1-4-1"  # 코번트리
    # 공식 선발만: 경기 ID는 채우고, 실제 선발·통계는 만들지 않는다
    assert query("SELECT apifootball_fixture_id FROM matches WHERE match_id = :m", m=ARS_COV)[0][0] == 1557367
    assert lineup(query, ARS_COV, 57) is None and query("SELECT count(*) FROM match_stats")[0][0] == 0
    assert query("SELECT source, item_count FROM collection_runs") == [["collect-lineups", 1]]


def test_official_uses_saved_links_first_and_leaves_actual_alone(seeded, store, connect, query):
    load(store, connect, bundle())
    actual = query("SELECT * FROM lineups WHERE kind = 'actual' ORDER BY 1, 2")
    result = load_official(store, connect, official(), minute=1)
    # 실제 선발 적재가 저장한 짝 21개를 먼저 쓰고, 저장되지 않은 weak 짝(Gabriel)은 스쿼드에서 다시 찾는다
    stages = result["lineupCheck"]["byStage"]
    assert (stages["saved"]["mapped"], stages["weak"]["mapped"], result["lineupCheck"]["newPlayerLinks"]) == (21, 1, 0)
    assert query("SELECT * FROM lineups WHERE kind = 'actual' ORDER BY 1, 2") == actual
    assert query("SELECT kind, count(*) FROM lineups WHERE match_id = :m GROUP BY 1 ORDER BY 1", m=ARS_COV) == [
        ["actual", 2], ["official", 2]]
    # 경기 후 실제 선발을 다시 적재해도 공식 선발은 그대로 (5단계 예상 적중 계산에 쓴다)
    official_rows = query("SELECT * FROM lineups WHERE kind = 'official' ORDER BY 1, 2")
    load(store, connect, bundle(), minute=2)
    assert query("SELECT * FROM lineups WHERE kind = 'official' ORDER BY 1, 2") == official_rows


def test_official_squad_excludes_departed_players_and_reports_conflicts(seeded, store, connect, query):
    by_name = {p["web_name"]: p["player_id"] for p in seeded["players"]}
    query("UPDATE players SET status = 'u' WHERE player_id = :p", p=by_name["Saka"])  # 이적·임대 → 후보 아님
    query("UPDATE players SET apifootball_id = 999999 WHERE player_id = :p", p=by_name["Ødegaard"])
    result = load_official(store, connect, official())

    assert [u["name"] for u in result["unmapped"]] == ["Bukayo Saka"]
    assert [(c["name"], c["fplPlayerId"]) for c in result["conflicts"]] == [("Martin Ødegaard", by_name["Ødegaard"])]
    assert result["lineupCheck"]["mapped"] == 20
    slots = lineup(query, ARS_COV, 57, "official")[3]
    # 매핑하지 못한 자리(Ødegaard 4:2, Saka 4:3)도 줄·순서·grid는 남는다
    assert [(s["line"], s["order"], s["grid"]) for s in slots if s["player_id"] is None] == [
        ("MID", 4, "4:2"), ("MID", 5, "4:3")]
    assert query("SELECT apifootball_id FROM players WHERE player_id = :p", p=by_name["Ødegaard"])[0][0] == 999999


@pytest.mark.parametrize("status, reason", [("1H", "alreadyStarted"), ("FT", "alreadyStarted"),
                                            ("PST", "notScheduled"), ("TBD", "notScheduled")])
def test_started_or_unscheduled_official_raw_is_rejected(seeded, store, connect, query, status, reason):
    result = load_official(store, connect, official(status=status))
    assert (result["upserted"], result["skippedBy"]) == (0, {reason: 1})
    assert query("SELECT count(*) FROM lineups")[0][0] == 0


def test_incomplete_official_lineup_is_rejected(seeded, store, connect, query):
    payload = official(FX_ARS_COV, FX_HUL_MUN)
    af.fixture_of(payload["fixtures"][FX_ARS_COV])["lineups"].pop()
    af.fixture_of(payload["fixtures"][FX_HUL_MUN])["lineups"][0]["startXI"].pop()
    result = load_official(store, connect, payload)
    assert (result["upserted"], result["skippedBy"]) == (0, {"incompleteLineup": 2})


def test_an_older_official_bundle_is_ignored(seeded, store, connect, query):
    load_official(store, connect, official())
    rows = query("SELECT * FROM lineups ORDER BY 1, 2, 3")
    older = official()
    older["fetchedAt"] = {k: "2026-08-21T17:50:00+00:00" for k in older["fetchedAt"]}
    af.fixture_of(older["fixtures"][FX_ARS_COV])["lineups"][0]["formation"] = "3-5-2"
    result = load_official(store, connect, older, minute=1)
    assert (result["upserted"], result["skippedBy"], result["stale"]) == (0, {"olderThanStored": 1},
                                                                          {"stats": 0, "lineups": 2})
    assert query("SELECT * FROM lineups ORDER BY 1, 2, 3") == rows


def test_official_loading_twice_is_idempotent(seeded, store, connect, query):
    load_official(store, connect, official(FX_ARS_COV, FX_HUL_MUN))
    first = snapshot(query)
    second = load_official(store, connect, official(FX_ARS_COV, FX_HUL_MUN), minute=1)
    assert snapshot(query) == as_saved(first)
    stages = second["lineupCheck"]["byStage"]
    assert (stages["saved"]["mapped"], stages["weak"]["mapped"], second["lineupCheck"]["newPlayerLinks"]) == (43, 1, 0)


def test_official_fills_fixture_id_reports_a_changed_one_and_skips_unknown_match(seeded, store, connect, query):
    query("UPDATE matches SET apifootball_fixture_id = 1 WHERE match_id = :m", m=ARS_COV)
    result = load_official(store, connect, official(FX_ARS_COV, FX_HUL_MUN))
    assert result["fixtureIdChanged"] == [{"matchId": ARS_COV, "from": 1, "to": 1557367}]
    assert query("SELECT match_id, apifootball_fixture_id FROM matches ORDER BY 1") == [[ARS_COV, 1557367],
                                                                                       [HUL_MUN, 1557368]]
    query("DELETE FROM lineups")
    query("DELETE FROM player_match_stats WHERE match_id = :m", m=HUL_MUN)
    query("DELETE FROM matches WHERE match_id = :m", m=HUL_MUN)
    result = load_official(store, connect, official(FX_ARS_COV, FX_HUL_MUN), minute=1)
    assert (result["upserted"], result["skippedBy"]) == (1, {"matchNotFound": 1})


def test_match_starters_squad_mode_is_stricter():
    from load_to_rds.api_football import Starter, match_starters

    players = {1: {"first_name": "Jordan", "second_name": "Henderson", "web_name": "Henderson", "position": "MID"},
               2: {"first_name": "Yeremy", "second_name": "Pino Santos", "web_name": "Yeremy", "position": "MID"},
               3: {"first_name": "Tymur", "second_name": "Tutierov", "web_name": "Tutierov", "position": "MID"}}
    starters = [Starter(30, "D. Henderson", "G", "1:1", 0), Starter(20, "Y. Pino", "F", "4:1", 1),
                Starter(10, "Timur Tuterov", "F", "4:2", 2)]
    # FPL 선발 11명 안(actual)에서도 D. Henderson(GK) ↔ Jordan Henderson(MID)는 성만 같고 이니셜·포지션이 다 달라
    # 짝이 아니다. Y. Pino는 겹치는 단어(weak), 남은 API 선수가 둘이라 남은 한 쌍도 없다
    assert match_starters(starters, {1, 2, 3}, players) == {20: (2, "weak")}
    # 스쿼드(official)에서는 골키퍼↔미드필더, 약한 단계의 포지션 불일치, 남은 한 쌍을 짓지 않는다
    assert match_starters(starters, {1, 2, 3}, players, squad=True) == {}
    # 포지션이 맞으면 스쿼드에서도 짓는다
    assert match_starters([Starter(40, "J. Henderson", "M", "3:1", 0)], {1, 2, 3}, players, squad=True) == {
        40: (1, "strong")}


def test_strong_needs_compatible_position_and_matching_initial():
    from load_to_rds.api_football import Starter, match_starters

    players = {1: {"first_name": "Reece", "second_name": "James", "web_name": "James", "position": "DEF"},
               2: {"first_name": "Abdul", "second_name": "Fatawu", "web_name": "Fatawu", "position": "MID"},
               3: {"first_name": "Dean", "second_name": "Henderson", "web_name": "Henderson", "position": "GKP"},
               4: {"first_name": "Jordan", "second_name": "Henderson", "web_name": "Henderson", "position": "MID"}}
    # 풀백이 API에서 M이어도 COMPATIBLE(M ↔ DEF)이고 이니셜이 같으면 strong
    assert match_starters([Starter(10, "R. James", "M", "3:1", 0)], {1}, players) == {10: (1, "strong")}
    # 성 일치인데 이니셜이 다르면 weak (포지션이 같아 짝은 짓는다)
    assert match_starters([Starter(20, "I. Fatawu", "M", "3:2", 0)], {2}, players) == {20: (2, "weak")}
    # 이니셜이 없는 이름은 이니셜을 보지 않는다
    assert match_starters([Starter(30, "Henderson", "G", "1:1", 0)], {3}, players) == {30: (3, "strong")}
    # 성만 같고 이니셜·포지션이 다 다르면 남은 한 쌍으로도 짓지 않는다
    assert match_starters([Starter(40, "D. Henderson", "G", "1:1", 0)], {4}, players) == {}


def test_a_written_out_first_name_must_match_too():
    from load_to_rds.api_football import Starter, match_starters

    players = {1: {"first_name": "Jordan", "second_name": "Henderson", "web_name": "Henderson", "position": "MID"},
               2: {"first_name": "Lewis", "second_name": "Hall", "web_name": "Hall", "position": "DEF"}}
    # 이름이 다 적혀 있어도 FPL first_name과 첫 글자가 달라야 weak (이니셜일 때와 같다). 짝은 그 라인업에만 쓴다
    for squad in (False, True):
        assert match_starters([Starter(10, "Dean Henderson", "M", "3:1", 0)], {1}, players, squad) == {10: (1, "weak")}
        assert match_starters([Starter(20, "Grant Hall", "D", "2:1", 0)], {2}, players, squad) == {20: (2, "weak")}
    # 첫 글자가 같으면 지금처럼 strong
    assert match_starters([Starter(30, "Jordan Henderson", "M", "3:1", 0)], {1}, players) == {30: (1, "strong")}
    assert match_starters([Starter(40, "Lew Hall", "D", "2:1", 0)], {2}, players, squad=True) == {40: (2, "strong")}


def test_one_word_name_needs_the_same_position_to_be_strong():
    from load_to_rds.api_football import Starter, match_starters

    players = {1: {"first_name": "Gabriel", "second_name": "dos Santos Magalhães", "web_name": "Gabriel",
                   "position": "DEF"}}
    # 한 단어 이름은 web_name과만 맞아 단서가 적다: M(API) ↔ DEF는 COMPATIBLE이어도 weak
    assert match_starters([Starter(10, "Gabriel", "M", "3:1", 0)], {1}, players) == {10: (1, "weak")}
    assert match_starters([Starter(10, "Gabriel", "M", "3:1", 0)], {1}, players, squad=True) == {10: (1, "weak")}
    assert match_starters([Starter(20, "Gabriel", "D", "2:1", 0)], {1}, players, squad=True) == {20: (1, "strong")}


def test_identical_multi_word_name_is_strong_whatever_the_position():
    from load_to_rds.api_football import Starter, match_starters

    players = {1: {"first_name": "Jarrod", "second_name": "Bowen", "web_name": "Bowen", "position": "FWD"},
               2: {"first_name": "Ollie", "second_name": "Watkins", "web_name": "Watkins", "position": "FWD"}}
    # FPL FWD인 선수가 API에서 D(윙백)로 나오면 COMPATIBLE(D: DEF·MID) 밖이다. 그래도 여러 단어 전체 이름이 같으면 strong이고,
    # 스쿼드(official)의 포지션 필터에서도 빼지 않는다
    for squad in (False, True):
        assert match_starters([Starter(10, "Jarrod Bowen", "D", "2:1", 0)], {1, 2}, players, squad) == {
            10: (1, "strong")}
    # 성만 같으면(이니셜) 스쿼드에서는 COMPATIBLE 밖이라 후보에서 빠진다
    assert match_starters([Starter(20, "J. Bowen", "D", "2:2", 0)], {1, 2}, players, squad=True) == {}


def test_a_wrong_full_name_pair_is_not_saved_on_load(seeded, store, connect, query):
    # 실제 적재에서도: API 'Bukayo Saka'를 'Tom Saka'로 바꾸면 FPL Bukayo Saka와 성만 같고 첫 글자가 달라 weak → 저장하지 않는다
    payload = bundle()
    for entry in api_lineup(payload, FX_ARS_COV, 0)["startXI"]:
        if entry["player"]["name"] == "Bukayo Saka":
            entry["player"]["name"] = "Tom Saka"
            api_id = entry["player"]["id"]
    result = load(store, connect, payload)
    assert result["lineupCheck"]["newPlayerLinks"] == 42
    assert query("SELECT count(*) FROM players WHERE apifootball_id = :a", a=api_id)[0][0] == 0
    saka = next(p["player_id"] for p in seeded["players"] if p["web_name"] == "Saka")
    slot = next(s for s in lineup(query, ARS_COV, 57)[3] if s["apifootball_id"] == api_id)
    assert (slot["player_id"], slot["mapped_by"]) == (saka, "weak")


def test_missing_parts_are_not_written_and_a_worse_refetch_keeps_the_good_values(seeded, store, connect, query):
    load(store, connect, bundle())
    stats_before = query("SELECT match_id, home_stats, away_stats, fetched_at FROM match_stats ORDER BY 1")
    ars_home_before = lineup(query, ARS_COV, 57)
    hul_away_before = lineup(query, HUL_MUN, 66)
    # 1시간 뒤 다시 받은 응답이 더 나쁘다: 아스널-코번트리는 통계가 둘 다 빈 배열이고 아스널 선발이 10명,
    # 헐-맨유는 홈 통계만 있고 맨유 라인업이 없다
    worse = shifted(bundle(), timedelta(hours=1))
    ars = af.fixture_of(worse["fixtures"][FX_ARS_COV])
    for team_stats in ars["statistics"]:
        team_stats["statistics"] = []
    ars["lineups"][0]["startXI"].pop()
    hul = af.fixture_of(worse["fixtures"][FX_HUL_MUN])
    hul["statistics"] = hul["statistics"][:1]
    hul["lineups"] = hul["lineups"][:1]
    result = load(store, connect, worse, minute=1)

    assert result["warnings"] == {"noStatistics": 1, "incompleteStatistics": 1, "incompleteTeamLineup": 1,
                                  "noTeamLineup": 1}
    assert (result["status"], result["upserted"]) == ("partial", 2)  # 데이터가 빠진 경고라 partial
    assert query("SELECT match_id, home_stats, away_stats, fetched_at FROM match_stats ORDER BY 1") == stats_before
    assert lineup(query, ARS_COV, 57) == ars_home_before and lineup(query, HUL_MUN, 66) == hul_away_before
    # 다 온 팀은 새 응답으로 덮는다
    assert query("SELECT fetched_at FROM lineups WHERE match_id = :m AND team_id = 1076 AND kind = 'actual'",
                 m=ARS_COV)[0][0] == datetime.fromisoformat(worse["fetchedAt"][FX_ARS_COV])


def test_first_load_of_an_incomplete_response_writes_only_the_complete_parts(seeded, store, connect, query):
    payload = bundle()
    ars = af.fixture_of(payload["fixtures"][FX_ARS_COV])
    ars["statistics"][1]["statistics"] = []
    ars["lineups"][1]["startXI"].append(copy.deepcopy(ars["lineups"][1]["startXI"][0]))  # 12명도 11명이 아니다
    result = load(store, connect, payload)
    assert result["warnings"] == {"incompleteStatistics": 1, "incompleteTeamLineup": 1}
    assert query("SELECT match_id FROM match_stats") == [[HUL_MUN]]
    assert lineup(query, ARS_COV, 57) is not None and lineup(query, ARS_COV, 1076) is None
