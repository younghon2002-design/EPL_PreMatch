"""fpl-best-xi 적재 (load_to_rds/best_xi.py, V17). Testcontainers PostgreSQL 16.

13라운드는 영훈이 PC에서 받은 실제 응답(tests/fixtures/fpl/best_xi_round13.json)이고 4-5-1이다.
"""

import copy
from datetime import datetime, timedelta, timezone

import pytest

from collect_fpl_history import handler as history
from common import storage
from conftest import fixture_json
from load_to_rds import best_xi
from load_to_rds import handler as loader
from test_collect_fpl_and_uk import FakeApi
from test_loader_role import loader_connect  # noqa: F401 (fixture)

ROUND13 = fixture_json("best_xi_round13.json", "fpl")
DREAM_TEAM = ROUND13["dreamTeam"]
ELEMENTS = {e["id"]: e for e in ROUND13["elements"]}
AT = datetime(2026, 12, 2, 4, 10, tzinfo=timezone.utc)
RUN_OK = {"collector": "collect-fpl-history", "status": "success", "calls": 1, "quota": None, "failed": [],
          "failedDates": [], "stoppedBy": None, "skipped": {}}
# FPL 팀 id → 우리 team_id (teams.fpl_id 시드)
OUR_TEAM = {3: 1044, 4: 402, 5: 397, 7: 1076, 9: 62, 14: 64, 15: 65, 17: 67}


def snapshot(**changes):
    out = {str(e["id"]): {"element_type": e["element_type"], "code": e["code"], "team": e["team"],
                          "teamFrom": "fixtures"} for e in ROUND13["elements"]}
    for element, change in changes.items():
        out[element.removeprefix("e")] = {**out.get(element.removeprefix("e"), {}), **change}
    return out


def round_entry(round_id=13, body=None, elements=None, **event_changes):
    event = {"id": round_id, "deadline_time": "2026-12-01T18:30:00Z", "finished": True, "data_checked": True,
             **event_changes}
    return {"event": event, "dreamTeam": copy.deepcopy(body or DREAM_TEAM), "elements": elements or snapshot(),
            "fetchedAt": "2026-12-02T04:10:00+00:00"}


def save_bundle(store, rounds, at=AT, run=None, season=2026):
    bundle = {"season": season, "previousKey": None, "bootstrapKey": "raw/fpl-bootstrap/2026-12-02/0400.json",
              "fixturesKey": "raw/fpl-fixtures/2026-12-02/0400.json", "newRounds": [], "rounds": rounds,
              "run": run or RUN_OK}
    return storage.save_raw(store, best_xi.SOURCE, bundle, at)


def seed_players(query, skip=()):
    for e in ROUND13["elements"]:
        if e["id"] in skip:
            continue
        query("INSERT INTO players (player_id, fpl_code, team_id, web_name, position, status) VALUES "
              "(:id, :code, :team, :name, :position, 'a')", id=e["id"], code=e["code"], team=OUR_TEAM[e["team"]],
              name=e["web_name"], position={1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}[e["element_type"]])


def load(store, connect, key):
    return loader.handler({"source": best_xi.SOURCE, "key": key}, None, store=store, connect=connect)


def stored_round(query, round_id=13):
    return query("SELECT season, top_player_id, top_player_fpl_code, top_points, deadline_at, fetched_at, source_key "
                 "FROM best_xi_rounds WHERE round = :r", r=round_id)


def stored_players(query, round_id=13):
    return query("SELECT slot, player_id, fpl_code, position, team_id, points FROM best_xi_players "
                 "WHERE round = :r ORDER BY slot", r=round_id)


def last_run(query):
    return query("SELECT source, status, item_count, details->'bestXiRounds', error FROM collection_runs "
                 "ORDER BY run_id DESC LIMIT 1")[0]


def test_round_13_loads_as_4_5_1_with_the_snapshot_values(store, connect, query):
    seed_players(query)
    key = save_bundle(store, {"13": round_entry()})
    result = load(store, connect, key)

    assert result["status"] == "success" and result["upserted"] == 1 and result["skippedBy"] == {}
    assert result["bestXiRounds"] == {"new": [13], "alreadyStored": 0, "skipped": {}}
    assert stored_round(query) == [[2026, 453, 201666, 15, datetime(2026, 12, 1, 18, 30, tzinfo=timezone.utc),
                                    datetime(2026, 12, 2, 4, 10, tzinfo=timezone.utc), key]]
    players = stored_players(query)
    assert [p[0] for p in players] == list(range(1, 12))
    assert [p[1] for p in players] == [p["element"] for p in DREAM_TEAM["team"]]
    positions = [p[3] for p in players]
    assert positions == ["GKP"] + ["DEF"] * 4 + ["MID"] * 5 + ["FWD"]
    assert "-".join(str(positions.count(x)) for x in ("DEF", "MID", "FWD")) == "4-5-1"
    assert [p[2] for p in players] == [ELEMENTS[p[1]]["code"] for p in players]
    assert [p[4] for p in players] == [OUR_TEAM[ELEMENTS[p[1]]["team"]] for p in players]
    assert [p[5] for p in players] == [p["points"] for p in DREAM_TEAM["team"]]
    assert last_run(query) == ["collect-fpl-history", "success", 1, {"new": [13], "alreadyStored": 0, "skipped": {}},
                               None]


def test_a_stored_round_never_changes(store, connect, query):
    seed_players(query)
    first = save_bundle(store, {"13": round_entry()})
    load(store, connect, first)
    changed = copy.deepcopy(DREAM_TEAM)
    changed["top_player"]["points"] = 99
    changed["team"][10]["points"] = 20
    elements = snapshot(e194={"team": 14, "code": 1})   # 선정 뒤 이적한 값이 와도
    later = save_bundle(store, {"13": round_entry(body=changed, elements=elements)}, at=AT + timedelta(days=7))
    query("UPDATE players SET team_id = 64 WHERE player_id = 194")

    result = load(store, connect, later)
    assert result["status"] == "success" and result["upserted"] == 0
    assert result["skippedBy"] == {"alreadyStored": 1} and result["bestXiRounds"]["alreadyStored"] == 1
    assert stored_round(query)[0][3] == 15 and stored_round(query)[0][6] == first
    assert stored_players(query)[10] == [11, 194, 230730, "FWD", 1076, 13]


@pytest.mark.parametrize("entry, reason", [
    (round_entry(12, data_checked=False), "notChecked"),
    (round_entry(12, finished=False), "notChecked"),
    (round_entry(11), "badRound"),                                          # 키 12와 event id가 다르다
    ({**round_entry(12), "fetchedAt": None}, "badRound"),
    (round_entry(12, deadline_time="2026-11-27"), "badRound"),
    (round_entry(12, body={**DREAM_TEAM, "team": DREAM_TEAM["team"][:10]}), "badTeam"),
    (round_entry(12, elements=snapshot(e155={"element_type": 1})), "badTeam"),     # GKP 2명
    (round_entry(12, elements=snapshot(e194={"element_type": 3})), "badTeam"),     # FWD 0명 (4-6-0)
    (round_entry(12, elements=snapshot(e113={"element_type": True})), "badTeam"),
    (round_entry(12, elements=snapshot(e366={"code": None})), "badTeam"),
    (round_entry(12, elements={k: v for k, v in snapshot().items() if k != "453"}), "badTeam"),
    (round_entry(12, elements=snapshot(e183={"team": 99})), "unknownTeam"),
])
def test_a_round_that_fails_a_check_is_skipped_and_the_next_bundle_retries_it(store, connect, query, entry, reason):
    seed_players(query)
    key = save_bundle(store, {"12": entry, "13": round_entry()})
    result = load(store, connect, key)
    assert result["status"] == "partial" and result["upserted"] == 1
    assert result["skippedBy"] == {reason: 1} and result["bestXiRounds"]["skipped"] == {"12": reason}
    assert [r[0] for r in query("SELECT round FROM best_xi_rounds")] == [13]
    assert query("SELECT count(*) FROM best_xi_players WHERE round = 12")[0][0] == 0
    assert last_run(query)[3]["skipped"] == {"12": reason}

    fixed = save_bundle(store, {"12": round_entry(12), "13": round_entry()}, at=AT + timedelta(days=7))
    again = load(store, connect, fixed)
    assert again["status"] == "success" and again["bestXiRounds"]["new"] == [12]
    assert again["skippedBy"] == {"alreadyStored": 1}


def test_a_player_not_loaded_yet_skips_the_round_until_fpl_bootstrap_brings_him(store, connect, query):
    seed_players(query, skip={194})
    key = save_bundle(store, {"13": round_entry()})
    assert load(store, connect, key)["skippedBy"] == {"unknownPlayer": 1}
    assert query("SELECT count(*) FROM best_xi_rounds")[0][0] == 0
    query("INSERT INTO players (player_id, fpl_code, team_id, web_name) VALUES (194, 230730, 1076, 'x')")
    assert load(store, connect, key)["bestXiRounds"]["new"] == [13]


def test_a_top_player_outside_the_eleven_must_be_a_known_player(store, connect, query):
    seed_players(query)
    body = copy.deepcopy(DREAM_TEAM)
    body["top_player"] = {"id": 7, "points": 20}
    elements = snapshot(e7={"element_type": 3, "code": 777, "team": 1})
    key = save_bundle(store, {"13": round_entry(body=body, elements=elements)})
    assert load(store, connect, key)["skippedBy"] == {"unknownPlayer": 1}


@pytest.mark.parametrize("new_round, status", [(False, "failed"), (True, "partial")])
def test_a_collector_failure_shows_in_the_status(store, connect, query, new_round, status):
    # 14라운드 403: 새로 넣은 라운드가 없으면 failed, 있으면 partial (handler.run_status)
    seed_players(query)
    if not new_round:
        load(store, connect, save_bundle(store, {"13": round_entry()}, at=AT - timedelta(days=1)))
    failed_run = {**RUN_OK, "status": "failed", "failed": [{"path": "/dream-team/14/", "error": "HTTP 403"}]}
    result = load(store, connect, save_bundle(store, {"13": round_entry()}, run=failed_run))
    assert result["status"] == status
    assert "collector run failed: failed calls 1" in last_run(query)[4]


@pytest.mark.parametrize("bundle", [[], {"rounds": []}, {"season": 2026}])
def test_a_bundle_without_rounds_is_a_parse_error(store, connect, query, bundle):
    key = storage.save_raw(store, best_xi.SOURCE, bundle, AT)
    with pytest.raises(Exception, match="no rounds"):
        load(store, connect, key)
    assert last_run(query)[1] == "failed"


def test_the_season_is_the_bundle_season(store, connect, query):
    # 수집이 '같은 시즌'을 판단한 값(묶음 season)을 쓴다. 라운드 마감일로 다시 계산하지 않는다
    seed_players(query)
    load(store, connect, save_bundle(store, {"13": round_entry(deadline_time="2027-07-02T18:30:00Z")}))
    assert stored_round(query)[0][0] == 2026


@pytest.mark.parametrize("season", [None, "2026", 2026.0, True, 1999, 2101])
def test_a_bundle_without_a_valid_season_is_a_parse_error(store, connect, query, season):
    seed_players(query)
    with pytest.raises(Exception, match="season must be an integer"):
        load(store, connect, save_bundle(store, {"13": round_entry()}, season=season))
    assert last_run(query)[1] == "failed" and stored_round(query) == []


def test_collected_bundles_load_through_pending_one_round_at_a_time(store, connect, query):
    # 수집 → pending 적재. 다음 확정 라운드가 오면 새 누적 원본에서 그 라운드만 들어간다
    seed_players(query)

    def collect(at, checked):
        events = [{"id": r, "deadline_time": f"2026-{8 + r // 5:02d}-0{1 + r % 5}T11:00:00Z", "finished": r <= checked,
                   "data_checked": r <= checked} for r in range(1, 16)]
        storage.save_raw(store, "fpl-bootstrap", {"events": events, "elements": ROUND13["elements"]}, at)
        storage.save_raw(store, "fpl-fixtures", [], at)
        api = FakeApi({f"/dream-team/{r}/": DREAM_TEAM for r in range(1, 16)} | {"/live/": {"elements": []}})
        return history.handler({"rounds": [1]}, None, fetch=api, sleep=lambda s: None, store=store,
                               now=at + timedelta(minutes=10))

    def pending(at):
        return loader.handler({"mode": "pending", "sources": [best_xi.SOURCE], "entryPoint": "manual"}, None,
                              store=store, connect=connect, now=at + timedelta(minutes=20))

    first_at = AT - timedelta(days=7)
    assert collect(first_at, 13)["bestXi"]["newRounds"] == list(range(1, 14))
    pending(first_at)
    assert query("SELECT count(*), max(round) FROM best_xi_rounds")[0] == [13, 13]
    assert query("SELECT count(*) FROM best_xi_players")[0][0] == 13 * 11

    assert collect(AT, 14)["bestXi"]["newRounds"] == [14]
    pending(AT)
    assert query("SELECT count(*), max(round) FROM best_xi_rounds")[0] == [14, 14]
    assert last_run(query)[2:4] == [1, {"new": [14], "alreadyStored": 13, "skipped": {}}]


def test_the_loader_role_loads_best_xi_with_insert_only(store, connect, query, loader_connect):  # noqa: F811
    # epl_loader에는 best_xi_* UPDATE가 없다: ON CONFLICT DO NOTHING은 INSERT 권한만 쓰므로 새 라운드·이미 있는 라운드 모두 된다
    seed_players(query)
    key = save_bundle(store, {"13": round_entry()})
    assert load(store, loader_connect, key)["bestXiRounds"]["new"] == [13]
    assert load(store, loader_connect, key)["skippedBy"] == {"alreadyStored": 1}
