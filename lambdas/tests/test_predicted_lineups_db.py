"""예상 선발(rule-v2)을 DB에 쓰기 (load_to_rds/predicted_lineups.py). Testcontainers PostgreSQL + V1~V9.

아스널(57)·첼시(61)·빌라(58)는 팀마다 GK x01(선발)·x02, DEF x11~x14(선발)·x15·x16, MID x21~x23(선발)·x24,
FWD x31~x33(선발)·x34 (x = 팀 번호 앞 두 자리를 쓰지 않고 팀별 100 단위: 57 → 5701…). 시각은 모두 DB 시계 기준이다.
"""

import json
import logging

import pytest

from conftest import LambdaContext
from load_to_rds import elo_baseline, predicted_lineups
from load_to_rds import handler as loader

pytestmark = pytest.mark.lineups

ARS, CHE, AVL = 57, 61, 58
POSITIONS = {1: "GKP", 2: "GKP", 11: "DEF", 12: "DEF", 13: "DEF", 14: "DEF", 15: "DEF", 16: "DEF",
             21: "MID", 22: "MID", 23: "MID", 24: "MID", 31: "FWD", 32: "FWD", 33: "FWD", 34: "FWD"}
STARTER_NUMBERS = (1, 11, 12, 13, 14, 21, 22, 23, 31, 32, 33)
PAST, TARGET = 9001, 9100


def pid(team, n):
    return team * 100 + n


def xi(team):
    return {pid(team, n) for n in STARTER_NUMBERS}


def add_squad(query, team, minutes=None):
    minutes = minutes if minutes is not None else {}
    numbers = sorted(POSITIONS)
    mins = [minutes.get(n, 900 if n in STARTER_NUMBERS else 300 - n) for n in numbers]
    # 한 문장으로 넣는다 (query는 문장마다 새 연결이라 한 줄씩이면 느리다)
    query("INSERT INTO players (player_id, team_id, web_name, position, status, minutes, starts) "
          "SELECT p, :t, w, pos, 'a', m, m / 90 FROM unnest(CAST(:p AS integer[]), CAST(:w AS text[]), "
          "CAST(:pos AS text[]), CAST(:m AS integer[])) AS v (p, w, pos, m)",
          t=team, p=[pid(team, n) for n in numbers], w=[f"T{team}P{n:02d}" for n in numbers],
          pos=[POSITIONS[n] for n in numbers], m=mins)


def add_match(query, match_id, home, away, hours, status="TIMED", season=2026):
    query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status) "
          "VALUES (:m, :season, 12, now() + make_interval(mins => CAST(:mins AS integer)), :h, :a, :st)",
          m=match_id, season=season, mins=int(hours * 60), h=home, a=away, st=status)


def add_stats(query, match_id, team, starters, bench=()):
    ids = sorted(starters) + sorted(bench)
    query("INSERT INTO player_match_stats (player_id, match_id, team_id, started, minutes) "
          "SELECT p, :m, :t, s, CASE WHEN s THEN 90 ELSE 20 END "
          "FROM unnest(CAST(:p AS integer[]), CAST(:s AS boolean[])) AS v (p, s)",
          m=match_id, t=team, p=ids, s=[p in set(starters) for p in ids])


@pytest.fixture
def seeded(query):
    """지난 경기 9001(4일 전, 둘 다 4-3-3)과 이틀 뒤 9100 아스널 vs 첼시."""
    for team in (ARS, CHE, AVL):
        add_squad(query, team)
    add_match(query, PAST, ARS, CHE, -96, status="FINISHED")
    add_stats(query, PAST, ARS, xi(ARS), bench=[pid(ARS, 15)])
    add_stats(query, PAST, CHE, xi(CHE))
    add_match(query, TARGET, ARS, CHE, 48)


def run_lineups(connect):
    return loader.handler({"mode": "lineups"}, None, connect=connect)


def pending(store, connect, context=None):
    return loader.handler({"mode": "pending", "days": 1}, context, store=store, connect=connect)


def rows(query, kind="predicted"):
    return {(r[0], r[1]): {"players": r[2], "method": r[3], "formation": r[4], "hit": r[5], "fetched": r[6],
                           "created": r[7]}
            for r in query("SELECT match_id, team_id, players, method, formation, hit_count, fetched_at, created_at "
                           "FROM lineups WHERE kind = :k", k=kind)}


def picked(query, match_id, team):
    return {s["player_id"] for s in rows(query)[(match_id, team)]["players"]}


def set_status(query, player_id, status, chance=None):
    query("UPDATE players SET status = :s, chance_of_playing_next = :c WHERE player_id = :p", s=status, c=chance,
          p=player_id)


def add_lineup(query, match_id, team, kind, player_ids):
    slots = [{"player_id": p, "line": "MID", "order": i, "badge": None, "grid": None}
             for i, p in enumerate(player_ids, start=1)]
    query("INSERT INTO lineups (match_id, team_id, kind, formation, players, method, fetched_at) "
          "VALUES (:m, :t, :k, '4-3-3', CAST(:p AS jsonb), 'api-football', now() - interval '1 hour')",
          m=match_id, t=team, k=kind, p=json.dumps(slots))


def lineup_runs(query):
    return query("SELECT status, item_count, details FROM collection_runs WHERE source = 'predicted-lineups' "
                 "ORDER BY run_id")


def add_run(query, source, status, minutes_ago, *, key=None, item_count=0):
    details = {"key": key, "skippedBy": {}} if key else {"trigger": "test"}
    query("INSERT INTO collection_runs (source, started_at, finished_at, status, item_count, details) "
          "VALUES (:src, now() - make_interval(mins => :m), "
          "CASE WHEN :status = 'running' THEN NULL ELSE now() - make_interval(mins => :m) + interval '1 second' END, "
          ":status, :n, CAST(:d AS jsonb))", src=source, m=minutes_ago, status=status, n=item_count,
          d=json.dumps(details))


# 쓰는 행

def test_manual_run_writes_both_teams_from_the_previous_match(seeded, connect, query):
    result = run_lineups(connect)
    assert result["mode"] == "lineups" and result["status"] == "success" and result["trigger"] == "manual"
    assert result["lineups"] == {"written": 2, "unchanged": 0, "notWritten": 0}
    assert result["basis"] == {"previous": 2, "seasonTop": 0, "gapMax": 0} and result["targets"] == 2
    got = rows(query)
    assert set(got) == {(TARGET, ARS), (TARGET, CHE)}
    for team in (ARS, CHE):
        row = got[(TARGET, team)]
        assert row["method"] == "rule-v2" and row["formation"] is None and row["hit"] is None
        assert row["fetched"] is not None
        assert {s["player_id"] for s in row["players"]} == xi(team)
        assert [s["line"] for s in row["players"]] == ["GKP"] + ["DEF"] * 4 + ["MID"] * 3 + ["FWD"] * 3
        assert all(s["grid"] is None and s["badge"] is None and s["pick"] == "kept" for s in row["players"])
    [(status, item_count, details)] = lineup_runs(query)
    assert status == "success" and item_count == 2
    assert "key" not in details and "skippedBy" not in details and details["trigger"] == "manual"


def test_running_again_changes_nothing(seeded, connect, query):
    run_lineups(connect)
    before = rows(query)
    result = run_lineups(connect)
    assert result["lineups"] == {"written": 0, "unchanged": 2, "notWritten": 0}
    assert rows(query) == before
    assert query("SELECT count(*) FROM lineups")[0][0] == 2


def test_a_status_change_before_kickoff_rewrites_the_row(seeded, connect, query):
    run_lineups(connect)
    first = rows(query)[(TARGET, ARS)]
    set_status(query, pid(ARS, 12), "i")
    result = run_lineups(connect)
    assert result["lineups"]["written"] == 1
    row = rows(query)[(TARGET, ARS)]
    assert {s["player_id"] for s in row["players"]} == (xi(ARS) - {pid(ARS, 12)}) | {pid(ARS, 15)}
    assert row["fetched"] > first["fetched"] and row["created"] == first["created"]


def test_a_new_method_rewrites_the_same_players(seeded, connect, query):
    run_lineups(connect)
    query("UPDATE lineups SET method = 'rule-v0' WHERE team_id = :t", t=ARS)
    assert run_lineups(connect)["lineups"]["written"] == 1
    assert rows(query)[(TARGET, ARS)]["method"] == "rule-v2"


def write_plan(connect, plan_rows):
    con = connect()
    try:
        return predicted_lineups.write(con, predicted_lineups.Plan(plan_rows, {}))["lineups"]
    finally:
        con.close()


def test_formation_is_written_and_compared_like_the_slots(seeded, connect, query):
    run_lineups(connect)
    slots = {team: json.dumps(rows(query)[(TARGET, team)]["players"], sort_keys=True) for team in (ARS, CHE)}
    # 한 번에 값과 None이 섞여도 된다 (text[]의 NULL 원소)
    assert write_plan(connect, [(TARGET, ARS, slots[ARS], "4-2-3-1"), (TARGET, CHE, slots[CHE], None)]) == {
        "written": 1, "unchanged": 1, "notWritten": 0}
    assert rows(query)[(TARGET, ARS)]["formation"] == "4-2-3-1" and rows(query)[(TARGET, CHE)]["formation"] is None
    # 슬롯·method가 같아도 formation만 다르면 다시 쓰고, 셋이 같으면 쓰지 않는다
    assert write_plan(connect, [(TARGET, ARS, slots[ARS], "4-2-3-1")])["written"] == 0
    assert write_plan(connect, [(TARGET, ARS, slots[ARS], None)])["written"] == 1
    assert rows(query)[(TARGET, ARS)]["formation"] is None


@pytest.mark.parametrize(("chance", "kept"), [(25, False), (50, True), (75, True)])
def test_doubtful_chance_from_the_db(seeded, connect, query, chance, kept):
    set_status(query, pid(ARS, 22), "d", chance)
    run_lineups(connect)
    slots = {s["player_id"]: s for s in rows(query)[(TARGET, ARS)]["players"]}
    assert (pid(ARS, 22) in slots) is kept
    if kept:
        assert slots[pid(ARS, 22)]["badge"] == "doubtful"
    else:
        assert slots[pid(ARS, 24)]["pick"] == "filled"


def test_transfer_and_no_candidate_left(seeded, connect, query):
    query("UPDATE players SET team_id = :t WHERE player_id = :p", t=AVL, p=pid(ARS, 31))
    set_status(query, pid(ARS, 34), "u")           # 남은 FWD 후보가 없다
    result = run_lineups(connect)
    got = picked(query, TARGET, ARS)
    assert pid(ARS, 31) not in got and pid(ARS, 32) in got and len(got) == 10
    assert result["short"] == [{"matchId": TARGET, "teamId": ARS, "short": {"FWD": 1}}]
    assert lineup_runs(query)[0][0] == "success"        # 11명을 못 채워도 정상 실행


# 대상

@pytest.mark.parametrize(("hours", "status", "written"), [
    (7 * 24 - 1 / 60, "TIMED", True),
    (7 * 24 + 1 / 60, "TIMED", False),
    (24, "SCHEDULED", True),
    (24, "POSTPONED", False),
    (-1 / 60, "TIMED", False),                # 킥오프가 1분 지남 (상태가 아직 TIMED)
    (-1, "IN_PLAY", False),
], ids=["7d-minus-1min", "7d-plus-1min", "scheduled", "postponed", "kicked-off", "in-play"])
def test_only_open_matches_in_the_next_seven_days(seeded, connect, query, hours, status, written):
    add_match(query, 9200, AVL, ARS, hours, status=status)
    run_lineups(connect)
    assert ((9200, AVL) in rows(query)) is written


def test_only_the_current_season(seeded, connect, query):
    add_match(query, 9200, AVL, ARS, 24, season=2025)
    run_lineups(connect)
    assert (9200, AVL) not in rows(query)


def test_a_team_without_players_is_not_a_target(seeded, connect, query):
    add_match(query, 9200, AVL, 397, 24)
    result = run_lineups(connect)
    assert (9200, AVL) in rows(query) and (9200, 397) not in rows(query) and result["targets"] == 3


def test_two_matches_for_one_team_in_the_window(seeded, connect, query):
    add_match(query, 9101, AVL, ARS, 5 * 24)
    set_status(query, pid(ARS, 21), "s")
    run_lineups(connect)
    assert picked(query, TARGET, ARS) == picked(query, 9101, ARS)
    assert pid(ARS, 21) not in picked(query, 9101, ARS)
    # 첫 경기가 끝나 기록이 들어오면 둘째 경기는 그 경기로 다시 계산된다 (징계 해제도 반영)
    query("UPDATE matches SET status = 'FINISHED', kickoff_at = now() - interval '2 hours' WHERE match_id = :m",
          m=TARGET)
    add_stats(query, TARGET, ARS, (xi(ARS) - {pid(ARS, 33)}) | {pid(ARS, 34)})
    set_status(query, pid(ARS, 21), "a")
    run_lineups(connect)
    assert picked(query, 9101, ARS) == (xi(ARS) - {pid(ARS, 33)}) | {pid(ARS, 34)}


def test_a_match_moved_out_of_the_window_keeps_updating(seeded, connect, query):
    run_lineups(connect)
    query("UPDATE matches SET kickoff_at = now() + interval '10 days' WHERE match_id = :m", m=TARGET)
    add_match(query, 9200, AVL, ARS, 11 * 24)
    set_status(query, pid(ARS, 12), "i")
    run_lineups(connect)
    assert pid(ARS, 12) not in picked(query, TARGET, ARS)
    assert (9200, AVL) not in rows(query)              # 창 밖이고 예상 행이 없던 경기는 새로 만들지 않는다


def test_no_finished_match_uses_season_top(query, connect):
    add_squad(query, ARS)
    add_squad(query, CHE, minutes={n: 0 for n in POSITIONS})
    add_match(query, TARGET, ARS, CHE, 48)
    result = run_lineups(connect)
    assert result["basis"]["seasonTop"] == 1 and result["skipped"] == {"noMinutes": 1}
    assert {s["pick"] for s in rows(query)[(TARGET, ARS)]["players"]} == {"seasonTop"}
    assert (TARGET, CHE) not in rows(query)


# 고정

def test_kickoff_freezes_the_row(seeded, connect, query):
    run_lineups(connect)
    before = rows(query)
    query("UPDATE matches SET kickoff_at = now() - interval '1 minute' WHERE match_id = :m", m=TARGET)
    set_status(query, pid(ARS, 12), "i")
    run_lineups(connect)
    assert rows(query) == before


def test_an_official_lineup_freezes_that_team(seeded, connect, query):
    run_lineups(connect)
    before = rows(query)
    add_lineup(query, TARGET, ARS, "official", sorted(xi(ARS)))
    for team in (ARS, CHE):
        set_status(query, pid(team, 12), "i")
    run_lineups(connect)
    after = rows(query)
    assert after[(TARGET, ARS)] == before[(TARGET, ARS)]
    assert pid(CHE, 12) not in picked(query, TARGET, CHE)


def test_an_official_lineup_first_means_no_prediction(seeded, connect, query):
    add_lineup(query, TARGET, ARS, "official", sorted(xi(ARS)))
    run_lineups(connect)
    assert set(rows(query)) == {(TARGET, CHE)}


def test_not_ready_keeps_the_existing_row(seeded, connect, query):
    run_lineups(connect)
    before = rows(query)
    # 어제 끝난 경기의 fpl-history가 아직 없다: 새 행을 옛 경기로 바꾸지 않는다
    add_match(query, 9002, CHE, ARS, -24, status="FINISHED")
    set_status(query, pid(ARS, 12), "i")
    result = run_lineups(connect)
    assert rows(query)[(TARGET, ARS)] == before[(TARGET, ARS)]
    assert {"matchId": TARGET, "teamId": ARS} in result["notReady"]
    # 행이 없으면 그 전 유효 경기로 만든다
    query("DELETE FROM lineups WHERE team_id = :t", t=ARS)
    result = run_lineups(connect)
    assert pid(ARS, 12) not in picked(query, TARGET, ARS) and result["basis"]["gapMax"] == 1


@pytest.mark.parametrize(("hours_ago", "kept"), [(47, True), (49, False)])
def test_not_ready_waits_at_most_48_hours(seeded, connect, query, hours_ago, kept):
    run_lineups(connect)
    before = rows(query)[(TARGET, ARS)]
    add_match(query, 9002, CHE, ARS, -hours_ago, status="FINISHED")
    set_status(query, pid(ARS, 12), "i")
    result = run_lineups(connect)
    assert (rows(query)[(TARGET, ARS)] == before) is kept
    assert ({"matchId": TARGET, "teamId": ARS} in result["notReady"]) is kept
    if not kept:
        assert pid(ARS, 12) not in picked(query, TARGET, ARS) and result["basis"]["gapMax"] == 1


# 적중 수

def test_hit_count_for_official_and_actual(seeded, connect, query):
    run_lineups(connect)
    official = sorted(xi(ARS) - {pid(ARS, 33), pid(ARS, 32)}) + [pid(ARS, 34), None]
    add_lineup(query, TARGET, ARS, "official", official)
    add_lineup(query, TARGET, CHE, "official", sorted(xi(CHE)))
    fetched = {k: v["fetched"] for k, v in rows(query, "official").items()}
    result = run_lineups(connect)
    assert result["hitCount"] == {"updated": 2}
    got = rows(query, "official")
    assert got[(TARGET, ARS)]["hit"] == 9 and got[(TARGET, CHE)]["hit"] == 11
    assert {k: v["fetched"] for k, v in got.items()} == fetched
    # 실제 선발이 오고, 늦은 재수집으로 선수가 바뀌면 다시 센다
    add_lineup(query, TARGET, ARS, "actual", sorted(xi(ARS)))
    run_lineups(connect)
    assert rows(query, "actual")[(TARGET, ARS)]["hit"] == 11
    replaced = [{"player_id": p, "line": "MID", "order": 1, "badge": None, "grid": None}
                for p in sorted(xi(ARS) - {pid(ARS, 11)}) + [pid(ARS, 15)]]
    query("UPDATE lineups SET players = CAST(:p AS jsonb) WHERE kind = 'actual'", p=json.dumps(replaced))
    assert run_lineups(connect)["hitCount"] == {"updated": 1}
    assert rows(query, "actual")[(TARGET, ARS)]["hit"] == 10
    assert run_lineups(connect)["hitCount"] == {"updated": 0}


def test_hit_count_stays_null_without_a_prediction(seeded, connect, query):
    add_match(query, 9300, AVL, CHE, -48, status="FINISHED")
    add_lineup(query, 9300, AVL, "actual", sorted(xi(AVL)))
    run_lineups(connect)
    assert rows(query, "actual")[(9300, AVL)]["hit"] is None


# 자리 물려받기 (load_to_rds/lineup_grid.py)

# 직전 경기의 실제 자리 (선수 번호 → grid). 풀백은 id 순과 반대로 둔다
PAST_GRIDS = {1: "1:1", 14: "2:1", 12: "2:2", 11: "2:3", 13: "2:4", 23: "3:1", 21: "3:2", 22: "3:3",
              33: "4:1", 31: "4:2", 32: "4:3"}


def add_actual(query, match_id, team, grids=None, formation="4-3-3", unmapped=()):
    """api_football 적재가 쓰는 모양의 actual 행. unmapped = player_id가 빈(매핑 실패) 선수 번호, apifootball_id = 80000 + id."""
    grids = PAST_GRIDS if grids is None else grids
    slots = [{"player_id": None if n in unmapped else pid(team, n), "line": "MID", "order": 1, "badge": None, "grid": g,
              "apifootball_id": 80000 + pid(team, n), "apifootball_name": f"A{n}", "mapped_by": None}
             for n, g in grids.items()]
    query("INSERT INTO lineups (match_id, team_id, kind, formation, players, method, fetched_at) "
          "VALUES (:m, :t, 'actual', :f, CAST(:p AS jsonb), 'api-football', now() - interval '1 hour')",
          m=match_id, t=team, f=formation, p=json.dumps(slots))


def grids(query, match_id, team):
    return {s["player_id"]: s["grid"] for s in rows(query)[(match_id, team)]["players"]}


def test_the_basis_actual_lineup_gives_grid_and_formation(seeded, connect, query):
    add_actual(query, PAST, ARS)
    result = run_lineups(connect)
    assert result["grid"] == {"placed": 1, "notPlaced": {"noActual": 1}, "viaApiId": 0, "unresolved": 0, "refilled": 0,
                              "teams": []}
    assert result["gridMissing"] == [{"matchId": TARGET, "teamId": CHE, "reason": "noActual"}]
    got = rows(query)
    assert got[(TARGET, ARS)]["formation"] == "4-3-3" and got[(TARGET, ARS)]["method"] == "rule-v2"
    assert grids(query, TARGET, ARS) == {pid(ARS, n): g for n, g in PAST_GRIDS.items()}
    defenders = [s["player_id"] for s in got[(TARGET, ARS)]["players"] if s["line"] == "DEF"]
    assert defenders == [pid(ARS, n) for n in (14, 12, 11, 13)]        # 줄 안 grid 순
    assert got[(TARGET, CHE)]["formation"] is None and set(grids(query, TARGET, CHE).values()) == {None}
    assert run_lineups(connect)["lineups"]["written"] == 0


def test_an_actual_lineup_loaded_later_fills_the_grid(seeded, store, connect, query):
    run_lineups(connect)
    assert rows(query)[(TARGET, ARS)]["formation"] is None
    # 경기 통계 적재(api-football-fixtures)가 직전 경기 실제 라인업을 넣은 뒤의 적재 → 다시 계산
    add_actual(query, PAST, ARS)
    add_run(query, "collect-match-stats", "success", -1, key="raw/api-football-fixtures/2026-11-26/0925.json",
            item_count=1)
    result = pending(store, connect)
    assert result["lineups"]["trigger"] == "newInputs" and result["lineups"]["lineups"]["written"] == 1
    assert rows(query)[(TARGET, ARS)]["formation"] == "4-3-3" and grids(query, TARGET, ARS)[pid(ARS, 13)] == "2:4"


@pytest.mark.parametrize("freeze", ["official", "kickoff"])
def test_a_frozen_rule_v1_row_is_not_rewritten_by_rule_v2(seeded, connect, query, freeze):
    # 규칙을 바꾸기 전(rule-v1)에 쓴 행. 공식 선발이 오거나 킥오프가 지나 고정된 뒤에는 method도, 다시 고르면 바뀔 선수도
    # (add_refill_history: 지금 계산하면 아스널 24 → 25) 그대로 둔다
    run_lineups(connect)
    query("UPDATE lineups SET method = 'rule-v1' WHERE kind = 'predicted'")
    before = rows(query)
    if freeze == "official":
        add_lineup(query, TARGET, ARS, "official", sorted(xi(ARS)))
    else:
        query("UPDATE matches SET kickoff_at = now() - interval '1 minute' WHERE match_id = :m", m=TARGET)
    add_refill_history(query)
    result = run_lineups(connect)
    after = rows(query)
    assert after[(TARGET, ARS)] == before[(TARGET, ARS)] and after[(TARGET, ARS)]["method"] == "rule-v1"
    assert pid(ARS, 25) not in picked(query, TARGET, ARS)
    if freeze == "official":
        # 고정되지 않은 첼시는 method가 바뀌어 한 번 다시 쓰인다(선수는 그대로)
        che, che_before = after[(TARGET, CHE)], before[(TARGET, CHE)]
        assert che["method"] == "rule-v2" and che["fetched"] > che_before["fetched"]
        assert che["players"] == che_before["players"]
        assert result["lineups"] == {"written": 1, "unchanged": 0, "notWritten": 0}
    else:
        assert after == before and result["targets"] == 0


def test_a_frozen_row_keeps_its_null_grid(seeded, connect, query):
    run_lineups(connect)
    before = rows(query)[(TARGET, ARS)]
    add_lineup(query, TARGET, ARS, "official", sorted(xi(ARS)))
    add_actual(query, PAST, ARS)
    run_lineups(connect)
    assert rows(query)[(TARGET, ARS)] == before


def test_a_filler_takes_the_grid_and_a_slot_without_player_id_uses_the_saved_link(seeded, connect, query):
    set_status(query, pid(ARS, 12), "i")
    query("UPDATE players SET apifootball_id = 80000 + player_id WHERE player_id = :p", p=pid(ARS, 21))
    add_actual(query, PAST, ARS, unmapped={21})
    result = run_lineups(connect)
    assert result["grid"]["placed"] == 1
    # READ_LINKS(players.apifootball_id)로 찾은 자리 수가 details에 남는다
    assert (result["grid"]["viaApiId"], result["grid"]["unresolved"]) == (1, 0)
    assert result["grid"]["teams"] == [{"matchId": TARGET, "teamId": ARS, "viaApiId": 1, "unresolved": 0}]
    got = grids(query, TARGET, ARS)
    assert got[pid(ARS, 15)] == "2:2" and got[pid(ARS, 21)] == "3:2" and pid(ARS, 12) not in got


def test_an_unknown_slot_leaves_the_team_by_line(seeded, connect, query):
    add_actual(query, PAST, ARS, unmapped={21})            # players.apifootball_id 짝도 없다
    result = run_lineups(connect)
    assert result["grid"]["notPlaced"] == {"unmatched": 1, "noActual": 1}
    assert (result["grid"]["viaApiId"], result["grid"]["unresolved"]) == (0, 1)
    assert rows(query)[(TARGET, ARS)]["formation"] is None and set(grids(query, TARGET, ARS).values()) == {None}


# 빈자리 다시 고르기 (12-12, load_to_rds/lineup_grid.py refill)

def add_refill_history(query):
    """아스널 MID 21(직전 경기 3:2)이 빠짐. 출전 시간 순 대체 선수는 24(276분), 예비 후보는 새 MID 25(200분).
    직전 경기 9001보다 앞선 9003·9004에서 24는 왼쪽 윙 4:1, 25는 3:2에 섰다(그 팀 출전 시간은 둘 다 180분)."""
    query("INSERT INTO players (player_id, team_id, web_name, position, status, minutes, starts) "
          "VALUES (:p, :t, 'T57P25', 'MID', 'a', 200, 2)", p=pid(ARS, 25), t=ARS)
    moves = {24: "4:1", 25: "3:2"}
    grids = {n: g for n, g in PAST_GRIDS.items() if g not in moves.values()} | moves
    for match_id, hours in ((9003, -300), (9004, -200)):
        add_match(query, match_id, ARS, AVL, hours, status="FINISHED")
        add_stats(query, match_id, ARS, {pid(ARS, n) for n in grids})
        add_actual(query, match_id, ARS, grids)
    add_actual(query, PAST, ARS)
    set_status(query, pid(ARS, 21), "i")


def test_a_spare_whose_usual_place_fits_replaces_the_filler(seeded, connect, query):
    add_refill_history(query)
    result = run_lineups(connect)
    assert result["grid"]["placed"] == 1 and result["grid"]["refilled"] == 1
    assert result["refills"] == [{"matchId": TARGET, "teamId": ARS, "out": [pid(ARS, 24)], "in": [pid(ARS, 25)]}]
    got = grids(query, TARGET, ARS)
    assert got[pid(ARS, 25)] == "3:2" and pid(ARS, 24) not in got and pid(ARS, 21) not in got and len(got) == 11
    assert next(s for s in rows(query)[(TARGET, ARS)]["players"] if s["player_id"] == pid(ARS, 25))["pick"] == "filled"
    assert run_lineups(connect)["lineups"]["written"] == 0       # 다시 돌려도 같다
    # 적중 수도 다시 고른 선수로 센다
    add_lineup(query, TARGET, ARS, "official", sorted((xi(ARS) - {pid(ARS, 21)}) | {pid(ARS, 25)}))
    run_lineups(connect)
    assert rows(query, "official")[(TARGET, ARS)]["hit"] == 11


# 언제 계산하나 (적재 뒤)

def test_nothing_new_means_no_run(seeded, store, connect, query):
    run_lineups(connect)
    result = pending(store, connect)
    assert "lineups" not in result and len(lineup_runs(query)) == 1


@pytest.mark.parametrize("key", ["raw/fpl-bootstrap/2026-11-26/0905.json", "raw/fpl-history/2026-11-26/0910.json",
                                 "raw/football-data-matches/2026-11-26/0900.json",
                                 "raw/api-football-fixtures/2026-11-26/0925.json",
                                 "raw/api-football-lineups/2026-11-26/1455.json",
                                 "raw/api-football-squads/2026-11-26/0930.json"])
def test_an_input_load_after_the_last_run_triggers_it(seeded, store, connect, query, key):
    run_lineups(connect)
    add_run(query, "collect-x", "success", -1, key=key, item_count=3)
    result = pending(store, connect)
    assert result["lineups"]["status"] == "success" and result["lineups"]["trigger"] == "newInputs"


def test_other_loads_do_not_trigger_it(seeded, store, connect, query):
    run_lineups(connect)
    add_run(query, "collect-news", "success", -1, key="raw/news/2026-11-26/0920.json", item_count=3)
    add_run(query, "collect-fpl", "success", -1, key="raw/fpl-bootstrap/2026-11-26/0905.json", item_count=0)
    assert "lineups" not in pending(store, connect)


def test_a_match_entering_the_window_triggers_it(seeded, store, connect, query):
    run_lineups(connect)
    add_match(query, 9200, AVL, ARS, 24)
    result = pending(store, connect)
    assert result["lineups"]["trigger"] == "missingLineups" and result["lineups"]["lineups"]["written"] == 2


def test_blocked_targets_do_not_rerun_every_five_minutes(seeded, store, connect, query):
    run_lineups(connect)
    add_match(query, 9200, AVL, ARS, 24)
    add_lineup(query, 9200, AVL, "official", sorted(xi(AVL)))
    add_lineup(query, 9200, ARS, "official", sorted(xi(ARS)))
    assert "lineups" not in pending(store, connect)


def test_too_little_lambda_time_defers(seeded, store, connect, query, caplog):
    with caplog.at_level(logging.WARNING):
        result = pending(store, connect, LambdaContext(10))
    assert result["lineups"] == {"status": "skipped", "reason": "timeLeft"} and lineup_runs(query) == []
    assert any("predicted_lineups not started" in r.getMessage() for r in caplog.records)


def test_a_recent_failure_is_not_retried_until_new_inputs(seeded, store, connect, query):
    add_run(query, "predicted-lineups", "failed", 10)
    assert pending(store, connect)["lineups"] == {"status": "skipped", "reason": "recentFailure"}
    add_run(query, "collect-fpl", "success", 5, key="raw/fpl-bootstrap/2026-11-26/0905.json", item_count=700)
    assert pending(store, connect)["lineups"]["trigger"] == "newInputs"


def test_a_failure_older_than_an_hour_is_retried(seeded, store, connect, query):
    add_run(query, "predicted-lineups", "failed", 61)
    assert pending(store, connect)["lineups"]["status"] == "success"


@pytest.mark.parametrize(("minutes_ago", "reason"), [(20, "recentFailure"), (5, "inProgress")])
def test_running_rows(seeded, store, connect, query, minutes_ago, reason):
    add_run(query, "predicted-lineups", "running", minutes_ago)
    assert pending(store, connect)["lineups"] == {"status": "skipped", "reason": reason}


def test_decide_without_any_runs():
    state = predicted_lineups.State(None, None, None, missing=False)
    assert predicted_lineups.decide(state) == (None, None)
    assert predicted_lineups.decide(predicted_lineups.State(None, None, None, missing=True)) == ("missingLineups",
                                                                                                None)


# 실패

def test_a_failing_run_is_recorded_and_keeps_the_load(seeded, store, connect, query, monkeypatch, caplog):
    def boom(inputs):
        raise RuntimeError("lineups exploded")

    monkeypatch.setattr(predicted_lineups, "compute", boom)
    with caplog.at_level(logging.INFO):
        result = pending(store, connect)
    assert result["status"] == "success"
    assert result["lineups"]["status"] == "failed" and "lineups exploded" in result["lineups"]["error"]
    assert [r[0] for r in lineup_runs(query)] == ["failed"] and rows(query) == {}
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("predicted_lineups failed" in m and "lineups exploded" in m for m in errors)


@pytest.mark.elo
def test_a_failing_elo_does_not_stop_the_lineups(seeded, store, connect, query, monkeypatch):
    def boom(con):
        raise RuntimeError("elo state exploded")

    monkeypatch.setattr(elo_baseline, "read_state", boom)
    result = pending(store, connect)
    assert result["elo"]["status"] == "failed" and result["lineups"]["status"] == "success"
    assert set(rows(query)) == {(TARGET, ARS), (TARGET, CHE)}


def test_lineups_event_takes_no_other_fields(connect):
    with pytest.raises(loader.LoadError, match="Unknown lineups event field"):
        loader.handler({"mode": "lineups", "days": 1}, None, connect=connect)
