"""예상 선발 자리 물려받기 (load_to_rds/lineup_grid.py, predicted_lineups.compute의 연결). DB 없음.

선수·기준 경기는 test_lineup_rule.py와 같다(팀 1, 직전 경기 100의 선발 4-3-3: GK 1, DEF 11~14, MID 21~23, FWD 31~33).
기준 경기 실제 라인업의 자리는 선수 id 순과 다르게 둔다(왼쪽 풀백 14, 오른쪽 풀백 13 등): order가 id 순이 아니라 grid 순인지 보려고.
"""

import json
import random
from dataclasses import replace
from datetime import timedelta

import pytest

from load_to_rds import lineup_grid as grid
from load_to_rds import lineup_rule as rule
from load_to_rds import predicted_lineups
from test_lineup_rule import KICKOFF, TEAM, XI, match, squad

GRIDS = {1: "1:1", 14: "2:1", 12: "2:2", 11: "2:3", 13: "2:4", 23: "3:1", 21: "3:2", 22: "3:3",
         33: "4:1", 31: "4:2", 32: "4:3"}


def actual_slots(grids, unmapped=()):
    """api_football.slots 모양. unmapped = player_id가 비어 있는(매핑 실패) 선수. apifootball_id는 9000 + id."""
    return [{"player_id": None if pid in unmapped else pid, "line": "MID", "order": 1, "badge": None, "grid": g,
             "apifootball_id": 9000 + pid, "apifootball_name": f"A{pid}",
             "mapped_by": None if pid in unmapped else "saved"}
            for pid, g in grids.items()]


def lineup(match_id=100, grids=None, formation="4-3-3", unmapped=(), links=None):
    return grid.resolve(match_id, formation, actual_slots(GRIDS if grids is None else grids, unmapped), links or {})


NOT_GIVEN = object()


def place(players=None, matches=None, actual=NOT_GIVEN, history=None):
    players = players or squad()
    matches = [match()] if matches is None else matches
    p = rule.predict(TEAM, matches, players)
    basis = next((m for m in matches if m.match_id == p.basis_match_id), None)
    actual = lineup() if actual is NOT_GIVEN else actual
    history = ([actual] if actual else []) if history is None else history
    return p, grid.place(p, basis.starters if basis else frozenset(), actual, history, players)


def grids_of(placement):
    return {s["player_id"]: s["grid"] for s in placement.slots}


def assert_unplaced(p, placement, reason):
    """못 정하면 rule-v1 슬롯 그대로(grid 모두 None, order는 id 순)이고 formation None."""
    assert placement.reason == reason and placement.formation is None
    assert placement.slots == p.slots and all(s["grid"] is None for s in placement.slots)


# 물려받기

def test_all_kept_take_their_grid_and_the_formation():
    p, placed = place()
    assert placed.reason is None and placed.formation == "4-3-3" and grids_of(placed) == GRIDS
    # order는 줄 안 grid (행, 열) 순 (id 순이 아니다), 나머지 키는 그대로
    assert [(s["line"], s["order"], s["player_id"]) for s in placed.slots] == [
        ("GKP", 1, 1), ("DEF", 1, 14), ("DEF", 2, 12), ("DEF", 3, 11), ("DEF", 4, 13),
        ("MID", 1, 23), ("MID", 2, 21), ("MID", 3, 22), ("FWD", 1, 33), ("FWD", 2, 31), ("FWD", 3, 32)]
    assert all(s["pick"] == "kept" and s["badge"] is None for s in placed.slots)


def test_a_filler_takes_the_grid_of_the_player_it_replaces():
    # 15는 기준 경기 선발이 아니다(교체로 들어왔든 벤치였든 실제 라인업에 자리가 없다) → 뺀 12의 자리
    p, placed = place(squad(p12=dict(status="i")))
    assert placed.reason is None and 12 not in grids_of(placed)
    assert grids_of(placed)[15] == "2:2"
    assert next(s for s in placed.slots if s["player_id"] == 15)["pick"] == "filled"


def test_a_doubtful_keeper_keeps_the_badge_and_the_grid():
    p, placed = place(squad(p1=dict(status="d", chance=75)))
    keeper = placed.slots[0]
    assert keeper["player_id"] == 1 and keeper["grid"] == "1:1" and keeper["badge"] == "doubtful"


# 같은 포지션에서 둘 이상 빠짐

BOTH_FULL_BACKS_OUT = dict(p14=dict(status="i"), p13=dict(status="s"))     # 왼쪽 2:1, 오른쪽 2:4


def test_without_history_the_first_candidate_takes_the_back_left_grid():
    # 후보 순: 15(300분) → 16(200분). 기록이 없으면 (행, 열) 순 2:1 → 2:4
    p, placed = place(squad(**BOTH_FULL_BACKS_OUT))
    assert placed.reason is None and grids_of(placed)[15] == "2:1" and grids_of(placed)[16] == "2:4"


def test_without_history_the_tie_follows_candidate_order_not_player_id():
    # 16(400분)이 15(300분)보다 출전 시간이 많아 후보 순은 16 → 15다(id 순과 반대). 기록이 없으면 후보 순 ↔ (행, 열) 순
    p, placed = place(squad(**BOTH_FULL_BACKS_OUT, p16=dict(team_minutes=400, minutes=400)))
    assert [s["player_id"] for s in p.slots if s["pick"] == "filled"] == [15, 16]     # rule-v1 슬롯은 id 순
    assert placed.reason is None and grids_of(placed)[16] == "2:1" and grids_of(placed)[15] == "2:4"


@pytest.mark.parametrize("sixteen_minutes", [200, 400], ids=["15-first", "16-first"])
def test_two_full_backs_out_pair_by_their_usual_side(sixteen_minutes):
    # 다른 경기에서 16은 왼쪽(2:1), 15는 오른쪽(2:4)에 섰다 → 후보 순과 관계없이 평소 쪽으로
    earlier = lineup(90, {**{k: v for k, v in GRIDS.items() if k not in (13, 14)}, 16: "2:1", 15: "2:4"})
    players = squad(**BOTH_FULL_BACKS_OUT, p16=dict(team_minutes=sixteen_minutes, minutes=sixteen_minutes))
    p, placed = place(players, history=[earlier, lineup()])
    assert placed.reason is None and grids_of(placed)[16] == "2:1" and grids_of(placed)[15] == "2:4"


def test_only_one_filler_with_history_still_decides_the_pair():
    earlier = lineup(90, {**{k: v for k, v in GRIDS.items() if k != 13}, 16: "2:4"})
    p, placed = place(squad(**BOTH_FULL_BACKS_OUT), history=[earlier, lineup()])
    assert grids_of(placed)[16] == "2:4" and grids_of(placed)[15] == "2:1"


def test_midfield_pairing_also_looks_at_the_row():
    # 4-1-3-2: 수비형 21(3:1, 혼자라 가운데), 공격형 22(4:2, 셋 중 가운데). 둘 다 가로로는 가운데라 행만 다르다.
    # 21·22가 빠지고 24·25가 채운다(24가 후보 순 먼저)
    shape = {1: "1:1", 14: "2:1", 12: "2:2", 11: "2:3", 13: "2:4", 21: "3:1", 23: "4:1", 22: "4:2", 33: "4:3",
             31: "5:1", 32: "5:2"}
    basis = lineup(grids=shape, formation="4-1-3-2")
    out = squad(p21=dict(status="i"), p22=dict(status="i"))
    # 다른 경기에서 24는 공격형(4:2), 25는 수비형(3:1)
    earlier = lineup(90, {**{k: v for k, v in shape.items() if k not in (21, 22)}, 25: "3:1", 24: "4:2"},
                     formation="4-1-3-2")
    p, placed = place(out, actual=basis, history=[earlier, basis])
    assert placed.formation == "4-1-3-2" and grids_of(placed)[24] == "4:2" and grids_of(placed)[25] == "3:1"
    # 기록이 없으면 후보 순 ↔ (행, 열) 순: 24 → 3:1, 25 → 4:2
    p, placed = place(out, actual=basis, history=[basis])
    assert grids_of(placed)[24] == "3:1" and grids_of(placed)[25] == "4:2"


# 짝 비용: 앞뒤 > 넓이 > 좌우 (12-07)

# 리버풀 15R 560690의 기준 경기 560676 모양(4-2-3-1). MID 23 3:1·21 3:2(수비형 둘), 22 4:1(왼쪽 윙), FWD 31 4:2·33 4:3·32 5:1
SHAPE_4231 = {1: "1:1", 14: "2:1", 12: "2:2", 11: "2:3", 13: "2:4", 23: "3:1", 21: "3:2", 22: "4:1", 31: "4:2",
              33: "4:3", 32: "5:1"}
LIVERPOOL_OUT = dict(p21=dict(status="i"), p22=dict(status="i"))     # 맥알리스터 3:2, 바르콜라 4:1


def moved(match_id, moves, shape=None, formation="4-3-3"):
    """기준 모양에서 moves = {선수: 그 경기에서 선 grid}로 그 자리 주인만 바꾼 다른 경기의 실제 라인업."""
    shape = GRIDS if shape is None else shape
    taken = set(moves.values())
    return lineup(match_id, {**{k: v for k, v in shape.items() if v not in taken}, **moves}, formation=formation)


def liverpool_history():
    # 24 = 응구모하: 선발 4번 4:3·4:3·4:3·4:1(측면, 좌우를 오감). 25 = 뇨니: 선발 2번 3:1·3:1(수비형). 모두 4-2-3-1
    return [moved(91, {24: "4:3"}, SHAPE_4231, "4-2-3-1"), moved(92, {24: "4:3"}, SHAPE_4231, "4-2-3-1"),
            moved(93, {24: "4:3", 25: "3:1"}, SHAPE_4231, "4-2-3-1"),
            moved(94, {24: "4:1", 25: "3:1"}, SHAPE_4231, "4-2-3-1")]


def test_usual_width_is_averaged_per_match_not_taken_from_the_average_side():
    usual = grid.usual_positions(liverpool_history())
    # 응구모하: 좌우 평균은 가운데 오른쪽(2/3)이지만 넓이는 경기마다 1/3(측면)이라 평균도 1/3 (|2/3 - 0.5| = 1/6이 아니다)
    assert usual[24] == pytest.approx((0.75, 1 / 3, 2 / 3))
    assert usual[25] == pytest.approx((0.5, 0.25, 0.25))


@pytest.mark.parametrize("nyoni_minutes", [400, 600], ids=["ngumoha-first", "nyoni-first"])
def test_liverpool_round_15_the_winger_takes_the_wing_and_the_holder_the_holding_grid(nyoni_minutes):
    # 운영 12-07: 맥알리스터(3:2)·바르콜라(4:1)가 빠지고 응구모하(24)·뇨니(25)가 들어옴. 지금 식 Δy² + Δx²는
    # 자연스러운 짝 0.50 > 뒤바뀐 짝 0.14라 응구모하 3:2, 뇨니 4:1이었다. 새 비용은 0.025 < 0.133
    basis = lineup(grids=SHAPE_4231, formation="4-2-3-1")
    players = squad(**LIVERPOOL_OUT, p25=dict(team_minutes=nyoni_minutes, minutes=nyoni_minutes))
    p, placed = place(players, actual=basis, history=liverpool_history() + [basis])
    assert placed.reason is None and placed.formation == "4-2-3-1"
    assert grids_of(placed)[24] == "4:1" and grids_of(placed)[25] == "3:2"


def test_holding_and_attacking_fillers_keep_their_row_even_when_their_sides_pull_the_other_way():
    # 리버풀과 같은 두 자리(3:2 수비형 오른쪽, 4:1 윙 왼쪽). 24는 늘 오른쪽 윙(4:3), 25는 늘 왼쪽 수비형(3:1)이라
    # 좌우로는 뒤바뀐 짝이 가깝다. 줄이 먼저다
    history = [moved(91, {24: "4:3", 25: "3:1"}, SHAPE_4231, "4-2-3-1"),
               moved(92, {24: "4:3", 25: "3:1"}, SHAPE_4231, "4-2-3-1")]
    basis = lineup(grids=SHAPE_4231, formation="4-2-3-1")
    p, placed = place(squad(**LIVERPOOL_OUT), actual=basis, history=history + [basis])
    assert grids_of(placed)[24] == "4:1" and grids_of(placed)[25] == "3:2"


@pytest.mark.parametrize("central_minutes", [50, 200], ids=["winger-first", "central-first"])
def test_a_winger_who_switches_sides_still_takes_the_wide_grid(central_minutes):
    # 4-2-3-1 공격형 가운데(4:2, 31)·오른쪽(4:3, 33)이 빠짐. 34는 4:1·4:3을 오간 윙어(좌우 평균 0.5), 35는 늘 4:2.
    # 앞뒤·좌우만 보면 둘 다 (0.75, 0.5)라 후보 순에 맡겨지지만, 넓이는 34가 측면(1/3), 35가 가운데(0)다
    players = squad(p31=dict(status="i"), p33=dict(status="i"))
    players[35] = replace(players[34], player_id=35, web_name="P35", team_minutes=central_minutes,
                          minutes=central_minutes, starts=central_minutes // 90)
    history = [moved(91, {34: "4:1", 35: "4:2"}, SHAPE_4231, "4-2-3-1"),
               moved(92, {34: "4:3", 35: "4:2"}, SHAPE_4231, "4-2-3-1")]
    basis = lineup(grids=SHAPE_4231, formation="4-2-3-1")
    p, placed = place(players, actual=basis, history=history + [basis])
    assert placed.reason is None and grids_of(placed)[34] == "4:3" and grids_of(placed)[35] == "4:2"


@pytest.mark.parametrize("sixteen_minutes", [200, 400], ids=["15-first", "16-first"])
def test_width_beats_side_a_right_back_takes_the_left_back_grid(sixteen_minutes):
    # 왼쪽 풀백 14(2:1)·오른쪽 센터백 11(2:3)이 빠짐. 15는 평소 오른쪽 풀백(2:4), 16은 왼쪽 센터백(2:2).
    # 좌우로는 15 → 2:3, 16 → 2:1이 가깝지만 풀백은 풀백 자리로(넓이), 센터백은 센터백 자리로
    earlier = moved(90, {15: "2:4", 16: "2:2"})
    players = squad(p14=dict(status="i"), p11=dict(status="i"),
                    p16=dict(team_minutes=sixteen_minutes, minutes=sixteen_minutes))
    p, placed = place(players, history=[earlier, lineup()])
    assert placed.reason is None and grids_of(placed)[15] == "2:1" and grids_of(placed)[16] == "2:3"


# 실제 라인업 자리의 짝

def test_an_unmapped_slot_is_found_through_players_apifootball_id():
    p, placed = place(actual=lineup(unmapped={21}, links={9021: 21}))
    assert placed.reason is None and grids_of(placed)[21] == "3:2"
    assert lineup(unmapped={21}, links={9021: 21}).via_api_id == 1


def test_an_unmapped_slot_without_a_link_leaves_the_team_unplaced():
    actual = lineup(unmapped={21})
    assert actual.unresolved == 1 and len(actual.layout) == 11
    p, placed = place(actual=actual)
    assert_unplaced(p, placed, "unmatched")


def test_two_slots_resolving_to_one_player_are_not_guessed():
    # 22 자리의 player_id가 비었고 그 API id가 21과 이어져 있다 → 21이 두 자리 → 21·22 모두 못 찾음
    actual = lineup(unmapped={22}, links={9022: 21})
    assert 21 not in actual.grids and 22 not in actual.grids
    p, placed = place(actual=actual)
    assert_unplaced(p, placed, "unmatched")


@pytest.mark.parametrize("missing", [33, 12], ids=["kept-starter", "removed-starter"])
def test_a_starter_missing_from_the_actual_lineup_leaves_the_team_unplaced(missing):
    # FPL 선발과 API 선발이 다름: 남은 선수(33)든 뺀 선수(12, 자리를 넘겨줄 사람)든 자리를 모르면 정하지 않는다
    actual = lineup(grids={k: v for k, v in GRIDS.items() if k != missing})
    p, placed = place(squad(p12=dict(status="i")), actual=actual)
    assert_unplaced(p, placed, "unmatched")


# 못 정함

def test_no_actual_lineup_for_the_basis_match():
    p, placed = place(actual=None)
    assert_unplaced(p, placed, "noActual")
    assert [s["player_id"] for s in placed.slots if s["line"] == "DEF"] == [11, 12, 13, 14]   # id 순 그대로


def test_short_of_a_position():
    p, placed = place(squad(p31=dict(status="i"), p34=dict(status="u")))
    assert len(p.slots) == 10
    assert_unplaced(p, placed, "short")


def test_season_top_has_no_basis_match():
    p, placed = place(matches=[], actual=None)
    assert p.basis == "seasonTop"
    assert_unplaced(p, placed, "seasonTop")


@pytest.mark.parametrize("bad", [None, "x"], ids=["null", "not-row-col"])
def test_a_slot_without_a_grid(bad):
    p, placed = place(actual=lineup(grids={**GRIDS, 21: bad}))
    assert_unplaced(p, placed, "noGrid")


def test_two_starters_on_one_grid():
    p, placed = place(actual=lineup(grids={**GRIDS, 22: "3:2"}))
    assert_unplaced(p, placed, "noGrid")


def test_a_null_formation_still_gives_the_grids():
    p, placed = place(actual=lineup(formation=None))
    assert placed.reason is None and placed.formation is None and grids_of(placed) == GRIDS


def mismatched_prediction():
    """rule-v1이 만들지 않는 예상: 12(DEF)를 뺐는데 대체 선수가 24(MID). short는 비어 있다."""
    p = rule.predict(TEAM, [match()], squad(p12=dict(status="i")))
    slots = tuple(s for s in p.slots if s["player_id"] != 15) + (
        {"player_id": 24, "line": "MID", "order": 4, "badge": None, "grid": None, "pick": "filled"},)
    return rule.Prediction(slots, p.basis, p.basis_match_id, p.gap)


def test_fillers_that_do_not_match_the_removed_positions_are_a_rule_mismatch_not_short():
    p = mismatched_prediction()
    players = squad(p12=dict(status="i"))
    placed = grid.place(p, match().starters, lineup(), [lineup()], players)
    assert_unplaced(p, placed, "ruleMismatch")


# 결정성

def test_input_order_does_not_change_the_result():
    players = squad(**BOTH_FULL_BACKS_OUT)
    earlier = lineup(90, {**{k: v for k, v in GRIDS.items() if k not in (13, 14)}, 16: "2:1", 15: "2:4"})
    _, first = place(players, history=[earlier, lineup()])
    rng = random.Random(7)
    for _ in range(5):
        slots = actual_slots(GRIDS)
        rng.shuffle(slots)
        shuffled = grid.resolve(100, "4-3-3", slots, {})
        history = [earlier, shuffled]
        rng.shuffle(history)
        _, again = place(players, actual=shuffled, history=history)
        assert json.dumps(list(again.slots), sort_keys=True) == json.dumps(list(first.slots), sort_keys=True)


# predicted_lineups.compute의 연결 (Inputs를 직접 만든다)

def compute(past, actual, players=None):
    target = predicted_lineups.Target(500, TEAM, KICKOFF, False)
    inputs = predicted_lineups.Inputs(KICKOFF - timedelta(days=1), [target], {TEAM: past}, players or squad(), actual)
    return predicted_lineups.compute(inputs)


def test_compute_uses_the_actual_lineup_of_the_rule_basis():
    # 가장 최근 경기 101은 선발 10명이라 유효하지 않다 → 기준은 100. 101의 실제 라인업(4-4-2)은 쓰지 않는다
    latest = match(101, days_ago=2, starters=XI - {33})
    plan = compute([match(), latest], {(TEAM, 100): lineup(), (TEAM, 101): lineup(101, formation="4-4-2")})
    [(match_id, team_id, slots, formation)] = plan.rows
    assert formation == "4-3-3" and {s["player_id"]: s["grid"] for s in json.loads(slots)} == GRIDS
    assert plan.details["grid"] == {"placed": 1, "notPlaced": {}, "viaApiId": 0, "unresolved": 0, "teams": []}
    assert plan.details["gridMissing"] == []


def test_compute_reports_why_a_team_was_not_placed():
    plan = compute([match()], {})
    [(_, _, slots, formation)] = plan.rows
    assert formation is None and all(s["grid"] is None for s in json.loads(slots))
    assert plan.details["grid"] == {"placed": 0, "notPlaced": {"noActual": 1}, "viaApiId": 0, "unresolved": 0,
                                    "teams": []}
    assert plan.details["gridMissing"] == [{"matchId": 500, "teamId": TEAM, "reason": "noActual"}]


def test_compute_history_is_only_the_matches_before_the_target():
    # 경기 90에서 16은 왼쪽, 15는 오른쪽. 대상 뒤 경기 600(16 오른쪽, 15 왼쪽)이 섞이면 평균이 가운데로 같아져
    # 후보 순(15 → 2:1)이 되므로, 결과가 90대로면 600은 빠진 것이다
    later = match(600, days_ago=-3)
    after = lineup(600, {**{k: v for k, v in GRIDS.items() if k not in (13, 14)}, 16: "2:4", 15: "2:1"})
    flipped = lineup(90, {**{k: v for k, v in GRIDS.items() if k not in (13, 14)}, 16: "2:1", 15: "2:4"})
    players = squad(**BOTH_FULL_BACKS_OUT)
    past = [match(), match(90, days_ago=10, starters=XI - {13, 14} | {15, 16}), later]
    plan = compute(past, {(TEAM, 100): lineup(), (TEAM, 90): flipped, (TEAM, 600): after}, players)
    slots = {s["player_id"]: s["grid"] for s in json.loads(plan.rows[0][2])}
    assert slots[16] == "2:1" and slots[15] == "2:4"


def test_compute_counts_slots_found_through_the_link_and_slots_nobody_owns():
    # 21 자리는 player_id가 비었지만 apifootball_id 짝으로 찾고, 22 자리는 짝이 없어 못 찾는다 → unmatched
    plan = compute([match()], {(TEAM, 100): lineup(unmapped={21, 22}, links={9021: 21})})
    assert plan.details["grid"] == {
        "placed": 0, "notPlaced": {"unmatched": 1}, "viaApiId": 1, "unresolved": 1,
        "teams": [{"matchId": 500, "teamId": TEAM, "viaApiId": 1, "unresolved": 1}]}


def test_compute_sums_every_target_but_caps_the_team_list(monkeypatch):
    # 같은 팀의 두 경기가 같은 기준 경기(100)를 쓴다: 합은 대상마다 세고, 목록은 MAX_DETAIL_ITEMS까지
    monkeypatch.setattr(predicted_lineups, "MAX_DETAIL_ITEMS", 1)
    targets = [predicted_lineups.Target(500, TEAM, KICKOFF, False),
               predicted_lineups.Target(501, TEAM, KICKOFF + timedelta(days=3), False)]
    inputs = predicted_lineups.Inputs(KICKOFF - timedelta(days=1), targets, {TEAM: [match()]}, squad(),
                                      {(TEAM, 100): lineup(unmapped={21}, links={9021: 21})})
    details = predicted_lineups.compute(inputs).details["grid"]
    assert details["placed"] == 2 and details["viaApiId"] == 2 and details["unresolved"] == 0
    assert details["teams"] == [{"matchId": 500, "teamId": TEAM, "viaApiId": 1, "unresolved": 0}]


def test_compute_logs_a_rule_mismatch(monkeypatch, caplog):
    mismatch = mismatched_prediction()
    monkeypatch.setattr(predicted_lineups.rule, "predict", lambda *_: mismatch)
    with caplog.at_level("WARNING", logger=predicted_lineups.log.name):
        plan = compute([match()], {(TEAM, 100): lineup()}, squad(p12=dict(status="i")))
    assert plan.details["grid"]["notPlaced"] == {"ruleMismatch": 1}
    assert plan.details["gridMissing"] == [{"matchId": 500, "teamId": TEAM, "reason": "ruleMismatch"}]
    assert "do not match the removed positions" in caplog.text
