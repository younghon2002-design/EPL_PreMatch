"""예상 선발 rule-v1 순수 함수 (load_to_rds/lineup_rule.py). DB 없음.

팀 1의 직전 경기 선발은 4-3-3: GK 1, DEF 11~14, MID 21~23, FWD 31~33. 벤치는 GK 2(0분), DEF 15(300분)·16(200분),
MID 24·25, FWD 34.
"""

import random
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from load_to_rds import lineup_rule as rule
from load_to_rds.lineup_rule import PastMatch, Player

TEAM = 1
KICKOFF = datetime(2026, 11, 22, 15, 0, tzinfo=timezone.utc)
XI = frozenset({1, 11, 12, 13, 14, 21, 22, 23, 31, 32, 33})


def squad(**changes):
    """{player_id: Player}. changes는 {id: {필드: 값}}을 'p<id>=dict(...)'로 받는다."""
    base = {
        1: ("GKP", 900), 2: ("GKP", 0),
        11: ("DEF", 900), 12: ("DEF", 880), 13: ("DEF", 870), 14: ("DEF", 860), 15: ("DEF", 300), 16: ("DEF", 200),
        21: ("MID", 900), 22: ("MID", 850), 23: ("MID", 800), 24: ("MID", 500), 25: ("MID", 400),
        31: ("FWD", 900), 32: ("FWD", 700), 33: ("FWD", 650), 34: ("FWD", 100),
    }
    players = {pid: Player(pid, TEAM, f"P{pid:02d}", pos, "a", None, team_minutes=minutes, minutes=minutes,
                           starts=minutes // 90)
               for pid, (pos, minutes) in base.items()}
    for key, fields in changes.items():
        pid = int(key[1:])
        players[pid] = replace(players[pid], **fields)
    return players


def match(match_id=100, days_ago=4, starters=XI, rows=None):
    starters = frozenset(starters)
    return PastMatch(match_id, KICKOFF - timedelta(days=days_ago), starters,
                     len(starters) + 5 if rows is None else rows)


def ids(prediction):
    return {s["player_id"] for s in prediction.slots}


def slot(prediction, player_id):
    return next(s for s in prediction.slots if s["player_id"] == player_id)


def test_all_available_keeps_the_previous_eleven():
    p = rule.predict(TEAM, [match()], squad())
    assert ids(p) == XI and p.basis == "previous" and p.basis_match_id == 100 and p.gap == 0
    assert not p.not_ready and p.short == {} and p.reason is None
    assert {s["pick"] for s in p.slots} == {"kept"}
    assert all(s["badge"] is None and s["grid"] is None for s in p.slots)


def test_slots_go_by_line_then_player_id():
    p = rule.predict(TEAM, [match()], squad())
    assert [(s["line"], s["order"], s["player_id"]) for s in p.slots] == [
        ("GKP", 1, 1), ("DEF", 1, 11), ("DEF", 2, 12), ("DEF", 3, 13), ("DEF", 4, 14),
        ("MID", 1, 21), ("MID", 2, 22), ("MID", 3, 23), ("FWD", 1, 31), ("FWD", 2, 32), ("FWD", 3, 33)]


@pytest.mark.parametrize("status", ["i", "s", "u", "n"])
def test_unavailable_status_is_replaced_from_the_same_position(status):
    p = rule.predict(TEAM, [match()], squad(p12=dict(status=status)))
    assert 12 not in ids(p) and 15 in ids(p) and len(p.slots) == 11
    assert slot(p, 15)["pick"] == "filled" and slot(p, 15)["line"] == "DEF"


def test_a_transferred_starter_is_replaced():
    # EPL 안 이적은 status가 a인 채 team_id만 바뀐다
    p = rule.predict(TEAM, [match()], squad(p21=dict(team_id=2)))
    assert 21 not in ids(p) and 24 in ids(p) and slot(p, 24)["pick"] == "filled"


@pytest.mark.parametrize(("chance", "kept"), [(0, False), (25, False), (49, False), (50, True), (51, True),
                                              (75, True), (None, True)])
def test_doubtful_stays_with_a_badge_from_fifty_percent(chance, kept):
    p = rule.predict(TEAM, [match()], squad(p22=dict(status="d", chance=chance)))
    assert (22 in ids(p)) is kept
    if kept:
        assert slot(p, 22)["badge"] == "doubtful" and slot(p, 22)["pick"] == "kept"
    else:
        assert slot(p, 24)["pick"] == "filled"


def test_a_low_chance_without_the_doubtful_status_is_also_left_out():
    p = rule.predict(TEAM, [match()], squad(p31=dict(status="a", chance=25)))
    assert 31 not in ids(p) and 34 in ids(p)


def test_fill_order_is_team_minutes_then_fpl_minutes_then_starts_then_name():
    out = dict(status="i")
    tie = dict(team_minutes=500, minutes=500, starts=5)
    # 그 팀 출전 시간이 많은 쪽
    p = rule.predict(TEAM, [match()], squad(p21=out, p24=dict(team_minutes=100, minutes=2000),
                                            p25=dict(team_minutes=400, minutes=400)))
    assert 25 in ids(p)
    # 같으면 FPL 누적(다른 팀 출전 포함)
    p = rule.predict(TEAM, [match()], squad(p21=out, p24=dict(tie, minutes=400), p25=tie))
    assert 25 in ids(p)
    # 같으면 선발 수
    p = rule.predict(TEAM, [match()], squad(p21=out, p24=dict(tie, starts=4), p25=tie))
    assert 25 in ids(p)
    # 같으면 이름
    p = rule.predict(TEAM, [match()], squad(p21=out, p24=dict(tie, web_name="Zed"), p25=dict(tie, web_name="Abe")))
    assert 25 in ids(p) and 24 not in ids(p)


def test_two_vacancies_in_one_line_take_the_next_candidates():
    p = rule.predict(TEAM, [match()], squad(p11=dict(status="i"), p12=dict(status="s")))
    assert {15, 16} <= ids(p) and len(p.slots) == 11


def test_a_doubtful_filler_also_gets_the_badge():
    p = rule.predict(TEAM, [match()], squad(p12=dict(status="i"), p15=dict(status="d", chance=75)))
    assert slot(p, 15)["badge"] == "doubtful" and slot(p, 15)["pick"] == "filled"


def test_a_missing_keeper_is_replaced_by_the_backup_with_no_minutes():
    p = rule.predict(TEAM, [match()], squad(p1=dict(status="i")))
    assert slot(p, 2)["line"] == "GKP" and slot(p, 2)["pick"] == "filled"


def test_no_candidate_leaves_the_place_empty():
    p = rule.predict(TEAM, [match()], squad(p11=dict(status="i"), p15=dict(status="u"), p16=dict(team_id=2)))
    assert len(p.slots) == 10 and p.short == {"DEF": 1}
    assert [s["line"] for s in p.slots].count("DEF") == 3      # 다른 포지션으로 채우지 않는다


def test_a_bench_player_is_never_picked_twice():
    p = rule.predict(TEAM, [match()], squad(p11=dict(status="i"), p12=dict(status="i"), p13=dict(status="i"),
                                            p16=dict(status="i")))
    assert ids(p) & {15, 16} == {15} and p.short == {"DEF": 2}


# 예비 후보 (12-12): 뽑지는 않고 lineup_grid가 자리를 알 때 다시 고르는 데 쓴다

def test_a_vacancy_gives_the_next_candidate_of_that_position_as_a_spare():
    p = rule.predict(TEAM, [match()], squad(p12=dict(status="i")))
    assert 15 in ids(p) and 16 not in ids(p) and p.spares == {"DEF": (16,)}


def test_spares_follow_the_candidate_order():
    p = rule.predict(TEAM, [match()], squad(p12=dict(status="i"), p16=dict(team_minutes=400, minutes=400)))
    assert 16 in ids(p) and p.spares == {"DEF": (15,)}


def test_no_vacancy_means_no_spares():
    assert rule.predict(TEAM, [match()], squad(p22=dict(status="d", chance=75))).spares == {}


@pytest.mark.parametrize("bench", [dict(status="i"), dict(team_id=2), dict(chance=25)],
                         ids=["injured", "transferred", "low-chance"])
def test_an_unavailable_bench_player_is_not_a_spare(bench):
    p = rule.predict(TEAM, [match()], squad(p21=dict(status="i"), p25=bench))
    assert 24 in ids(p) and p.spares == {}


def test_a_picked_player_is_never_a_spare():
    # MID 21·22가 빠져 24·25가 다 들어가면 남은 MID가 없다. DEF는 빈자리가 없어 예비도 없다
    p = rule.predict(TEAM, [match()], squad(p21=dict(status="i"), p22=dict(status="s")))
    assert {24, 25} <= ids(p) and p.spares == {}


def test_spares_for_each_line_with_a_vacancy():
    p = rule.predict(TEAM, [match()], squad(p1=dict(status="i"), p11=dict(status="i"), p31=dict(status="i")))
    assert p.spares == {"DEF": (16,)}      # GK 2·FWD 34가 채워 GKP·FWD에는 남은 후보가 없다
    p = rule.predict(TEAM, [match()], squad(p11=dict(status="i"), p21=dict(status="i")))
    assert p.spares == {"DEF": (16,), "MID": (25,)}


def test_season_top_has_no_spares():
    assert rule.predict(TEAM, [], squad(p21=dict(status="i"))).spares == {}


def test_no_finished_match_uses_season_top_four_three_three():
    p = rule.predict(TEAM, [], squad(p21=dict(status="i")))
    assert p.basis == "seasonTop" and p.basis_match_id is None and p.gap is None
    assert ids(p) == (XI - {21}) | {24} and {s["pick"] for s in p.slots} == {"seasonTop"}
    assert [s["line"] for s in p.slots] == ["GKP"] + ["DEF"] * 4 + ["MID"] * 3 + ["FWD"] * 3


def test_season_top_with_no_minutes_at_all_makes_nothing():
    zero = dict(team_minutes=0, minutes=0, starts=0)
    p = rule.predict(TEAM, [], {pid: replace(pl, **zero) for pid, pl in squad().items()})
    assert p.slots == () and p.reason == "noMinutes" and p.basis is None


def test_no_players_makes_nothing():
    p = rule.predict(TEAM, [], {})
    assert p.slots == () and p.reason == "noPlayers"


def test_season_top_short_of_a_position():
    p = rule.predict(TEAM, [], {pid: pl for pid, pl in squad().items() if pl.position != "FWD" or pid == 31})
    assert p.short == {"FWD": 2} and len(p.slots) == 9


@pytest.mark.parametrize("latest", [
    match(200, days_ago=1, starters=XI - {33}),                       # 10명
    match(200, days_ago=1, starters=(XI - {33}) | {2}),               # GKP 2명
    match(200, days_ago=1, starters=(XI - {33}) | {99}),              # 포지션을 모르는 선수
], ids=["ten-starters", "two-keepers", "unknown-player"])
def test_an_invalid_latest_match_falls_back_to_the_valid_one_before(latest):
    p = rule.predict(TEAM, [latest, match(100, days_ago=4)], squad())
    assert p.basis_match_id == 100 and p.gap == 1 and not p.not_ready and ids(p) == XI


def test_no_rows_for_the_latest_match_is_not_ready():
    p = rule.predict(TEAM, [match(200, days_ago=1, starters=(), rows=0), match(100, days_ago=4)], squad())
    assert p.not_ready and p.basis_match_id == 100 and p.gap == 1


def test_the_most_recent_valid_match_wins():
    newer = (XI - {33}) | {34}
    p = rule.predict(TEAM, [match(100, days_ago=8), match(200, days_ago=4, starters=newer)], squad())
    assert p.basis_match_id == 200 and 34 in ids(p) and 33 not in ids(p)


def test_input_order_does_not_change_the_result():
    players = squad(p12=dict(status="i"), p22=dict(status="d", chance=50))
    matches = [match(100, days_ago=8), match(200, days_ago=4, starters=(XI - {33}) | {34}), match(300, days_ago=12)]
    expected = rule.predict(TEAM, matches, players)
    rng = random.Random(5)
    for _ in range(5):
        shuffled_players = dict(rng.sample(list(players.items()), len(players)))
        assert rule.predict(TEAM, rng.sample(matches, len(matches)), shuffled_players) == expected


def test_the_same_eleven_gives_the_same_slots_when_minutes_move():
    before = rule.predict(TEAM, [match()], squad())
    after = rule.predict(TEAM, [match()], squad(p11=dict(team_minutes=1, minutes=1), p33=dict(team_minutes=5000)))
    assert after.slots == before.slots
