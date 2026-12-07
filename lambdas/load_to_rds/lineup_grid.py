"""예상 선발 자리 물려받기 (12-06). 순수 파이썬이라 DB를 모른다.

lineup_rule.predict가 고른 선수(누구를 뽑는지)는 그대로 두고, 기준 경기(그 예상이 쓴 '가장 최근 유효 경기')의 그 팀 실제 라인업
(lineups kind actual: API-Football grid "행:열"과 formation)에서 자리만 물려받는다. predicted_lineups.compute가 부른다.

자리
    남은 선수(kept)      기준 경기에서 선 grid 그대로
    대체 선수(filled)    뺀 선수(기준 경기 FPL 선발 중 남지 못한 선수)의 grid. 같은 포지션끼리 짝짓는다(rule-v1이 같은 포지션으로만
                        채운다). 한 포지션에서 둘 이상 빠지면 대체 선수의 '평소 자리'와 빈 자리의 비용 합이 가장 작은 짝(12-07).
                        자리는 그 경기 안에서 정규화한 (앞뒤 y, 넓이 w, 좌우 x)다: y = (행 - 1) / (마지막 행 - 1),
                        x = (열 - 0.5) / 그 행 인원, w = |x - 0.5|(가운데 0, 좌우 무관). 평소 자리는 그 팀 이번 시즌 실제 라인업에서
                        선 자리의 항목별 평균이고, 넓이는 경기마다 구해 평균한다(좌우를 오가는 윙어가 가운데로 평균되지 않게).
                        비용 = 1·Δy² + 0.5·Δw² + 0.05·Δx²: 앞뒤(역할) > 넓이(가운데·측면) > 좌우. 좌우는 앞뒤·넓이가 같은 자리
                        (왼쪽·오른쪽 풀백 등)를 가르는 정도다. 기록이 없는 선수는 어느 자리든 비용 0이라, 같으면 후보 순
                        (candidate_key) ↔ grid (행, 열) 순의 첫 짝(기록이 없으면 먼저 뽑힌 선수가 뒤·왼쪽 자리)
    전부 아니면 없음     11명이고 11명 모두 grid가 정해지고 서로 다를 때만 grid와 기준 경기 formation(실제 행의 값 그대로)을 준다.
                        하나라도 못 정하면 grid는 모두 None, formation None(프론트가 줄 기준으로 그린다)
    order               grid가 있으면 줄(FPL 포지션) 안 grid (행, 열) 순(실제 라인업 적재 api_football.slots와 같은 뜻),
                        없으면 lineup_rule대로 선수 id 순. line은 그대로 지금 FPL 포지션

실제 라인업 자리 → 선수: 슬롯 player_id, 없으면 슬롯 apifootball_id = players.apifootball_id인 선수. 두 자리가 같은 선수로 풀리면
그 선수는 못 찾은 것으로 둔다(추측으로 고르지 않는다).

못 정한 이유(Placement.reason): seasonTop(기준 경기 없음), short(11명을 못 채움), noActual(기준 경기 실제 라인업 없음),
unmatched(기준 경기 FPL 선발의 자리를 실제 라인업에서 못 찾음), noGrid(찾은 자리에 grid가 없거나 겹침),
ruleMismatch(포지션마다 뺀 선수 수와 대체 선수 수가 다름. rule-v1은 같은 포지션으로만 채우므로 생기지 않는다: 생기면 선정 규칙과
이 모듈이 어긋난 것이라 short와 나눠 센다)
"""

import itertools
import re
from dataclasses import dataclass

from load_to_rds import lineup_rule as rule

GRID = re.compile(r"(\d+):(\d+)")

REASON_SEASON_TOP = "seasonTop"
REASON_SHORT = "short"
REASON_NO_ACTUAL = "noActual"
REASON_UNMATCHED = "unmatched"
REASON_NO_GRID = "noGrid"
REASON_RULE_MISMATCH = "ruleMismatch"
COST_DIGITS = 9                     # 거리 합을 이 자리에서 반올림해 비교한다(부동소수 잡음이 동점 규칙을 흔들지 않게)
# 짝 비용의 세 항(spot의 순서)과 무게(12-07): 앞뒤 y(어느 줄·역할) > 넓이 |x - 0.5|(가운데·측면, 좌우 무관) > 좌우 x.
# 넓이 0.5: 넓이 한 칸(가운데 ↔ 3명 줄 끝, Δw 1/3 → 0.056)이 5줄 포메이션의 줄 한 칸(Δy 0.25 → 0.0625)보다 작게.
# 좌우 0.05: 넓이가 좌우를 이기려면 0.125 미만(평소 오른쪽 풀백·왼쪽 센터백 → 왼쪽 풀백·오른쪽 센터백 자리면 풀백 → 풀백).
# 0.02로는 스리백 바깥 센터백 기록(넓이 1/3)이 많은 센터백이 풀백 자리로 끌렸다(로컬 원본 정답 비교).
# 1·0·1(Δy² + Δx²)은 리버풀 15R에서 좌우를 오가는 윙어를 수비형 자리에, 수비형을 윙 자리에 거꾸로 짝지었다
ROLE_WEIGHT = 1.0
WIDTH_WEIGHT = 0.5
SIDE_WEIGHT = 0.05


@dataclass(frozen=True)
class ActualLineup:
    """한 경기 한 팀의 실제 라인업. grids = {player_id: grid 또는 None}(누구인지 찾은 자리만),
    layout = 그 경기의 grid 전부(누구인지 모르는 자리 포함, 자리 정규화용), formation = API-Football 값."""
    match_id: int
    formation: str | None
    grids: dict
    layout: tuple
    unresolved: int = 0             # 누구인지 모르는 자리 수
    via_api_id: int = 0             # players.apifootball_id로 찾은 자리 수


@dataclass(frozen=True)
class Placement:
    slots: tuple                    # 슬롯 dict, 줄(GKP→FWD) → order 순
    formation: str | None
    reason: str | None              # None = 11명 자리를 모두 정함


def parse(grid):
    """"행:열" → (행, 열). 아니면 None."""
    m = GRID.fullmatch(grid) if isinstance(grid, str) else None
    return (int(m[1]), int(m[2])) if m else None


def resolve(match_id, formation, slots, api_to_player):
    """lineups.players(kind actual) → ActualLineup. api_to_player = {players.apifootball_id: player_id}."""
    owners, layout = {}, []
    unresolved = via = 0
    for s in slots:
        grid = s.get("grid")
        if parse(grid) is not None:
            layout.append(grid)
        pid = s.get("player_id")
        if pid is None and s.get("apifootball_id") is not None:
            pid = api_to_player.get(s["apifootball_id"])
            via += pid is not None
        if pid is None:
            unresolved += 1
            continue
        owners.setdefault(pid, []).append(grid)
    grids = {pid: found[0] for pid, found in owners.items() if len(found) == 1}
    return ActualLineup(match_id, formation, grids, tuple(layout), unresolved, via)


def normalize(grid, layout):
    """그 경기 안의 자리 (y, x): y = (행 - 1) / (마지막 행 - 1)(골키퍼 0, 가장 앞 1), x = (열 - 0.5) / 그 행 인원(왼쪽 0)."""
    row, col = parse(grid)
    rows = [parse(g)[0] for g in layout]
    last = max(rows)
    width = sum(1 for r in rows if r == row) or 1
    return ((row - 1) / (last - 1) if last > 1 else 0.0, (col - 0.5) / width)


def spot(grid, layout):
    """짝 비용을 재는 자리 (y, 넓이, x): normalize의 y·x와 넓이 |x - 0.5|(가운데 0, 측면일수록 큼)."""
    y, x = normalize(grid, layout)
    return (y, abs(x - 0.5), x)


def usual_positions(history):
    """{player_id: (y, 넓이, x)}: 실제 라인업들에서 선 자리(spot)의 항목별 평균. 넓이는 경기마다 구한 뒤 평균한다
    (x 평균에서 구하지 않는다). history는 같은 팀의 ActualLineup 목록."""
    sums = {}
    for lineup in history:
        for pid, grid in lineup.grids.items():
            if parse(grid) is None:
                continue
            acc = sums.setdefault(pid, [0.0, 0.0, 0.0, 0])
            for i, value in enumerate(spot(grid, lineup.layout)):
                acc[i] += value
            acc[3] += 1
    return {pid: (acc[0] / acc[3], acc[1] / acc[3], acc[2] / acc[3]) for pid, acc in sums.items()}


def pair(fillers, open_grids, usual, layout):
    """같은 포지션 대체 선수(후보 순) ↔ 빈 grid((행, 열) 순). {player_id: grid}.
    평소 자리와 빈 자리(spot)의 항목별 차이 제곱에 무게(ROLE·WIDTH·SIDE_WEIGHT)를 곱한 합이 가장 작은 순열,
    같으면 앞 순열(기록이 없으면 후보 순 ↔ (행, 열) 순)."""
    if len(fillers) == 1:
        return {fillers[0]: open_grids[0]}
    targets = [spot(g, layout) for g in open_grids]

    def cost(perm):
        total = 0.0
        for pid, i in zip(fillers, perm):
            u = usual.get(pid)
            if u is not None:
                t = targets[i]
                total += (ROLE_WEIGHT * (u[0] - t[0]) ** 2 + WIDTH_WEIGHT * (u[1] - t[1]) ** 2
                          + SIDE_WEIGHT * (u[2] - t[2]) ** 2)
        return round(total, COST_DIGITS)

    best = min(itertools.permutations(range(len(fillers))), key=cost)
    return {pid: open_grids[i] for pid, i in zip(fillers, best)}


def place(prediction, starters, actual, history, players):
    """prediction = lineup_rule.Prediction, starters = 기준 경기 FPL 선발 player_id(PastMatch.starters),
    actual = 기준 경기 그 팀 ActualLineup 또는 None, history = 그 팀의 대상 킥오프 전 ActualLineup들(기준 경기 포함),
    players = {player_id: lineup_rule.Player}."""
    def unplaced(reason):
        return Placement(prediction.slots, None, reason)

    if prediction.basis != rule.BASIS_PREVIOUS:
        return unplaced(REASON_SEASON_TOP)
    if prediction.short or len(prediction.slots) != rule.STARTERS:
        return unplaced(REASON_SHORT)
    if actual is None:
        return unplaced(REASON_NO_ACTUAL)
    if any(pid not in actual.grids for pid in starters):
        return unplaced(REASON_UNMATCHED)
    if any(parse(actual.grids[pid]) is None for pid in starters):
        return unplaced(REASON_NO_GRID)
    picks = {s["player_id"]: s["pick"] for s in prediction.slots}
    grid_of = {pid: actual.grids[pid] for pid, pick in picks.items() if pick == rule.PICK_KEPT}
    removed = [pid for pid in starters if pid not in grid_of]
    fillers = [pid for pid, pick in picks.items() if pick == rule.PICK_FILLED]
    usual = None
    for position in rule.LINES:
        open_grids = sorted((actual.grids[p] for p in removed if players[p].position == position), key=parse)
        group = sorted((p for p in fillers if players[p].position == position),
                       key=lambda p: rule.candidate_key(players[p]))
        if len(open_grids) != len(group):       # rule-v1이면 같다(같은 포지션으로만 채움). 다르면 규칙과 어긋난 것
            return unplaced(REASON_RULE_MISMATCH)
        if not group:
            continue
        if usual is None and len(group) > 1:
            usual = usual_positions(history)
        grid_of.update(pair(group, open_grids, usual or {}, actual.layout))
    if len(grid_of) != rule.STARTERS or len(set(grid_of.values())) != rule.STARTERS:
        return unplaced(REASON_NO_GRID)
    slots = []
    for line in rule.LINES:
        in_line = sorted((s for s in prediction.slots if s["line"] == line),
                         key=lambda s: parse(grid_of[s["player_id"]]))
        for order, s in enumerate(in_line, start=1):
            slots.append({**s, "order": order, "grid": grid_of[s["player_id"]]})
    return Placement(tuple(slots), actual.formation, None)
