"""예상 선발 자리 물려받기 (12-06)와 빈자리 다시 고르기 (12-12). 순수 파이썬이라 DB를 모른다.

lineup_rule.predict가 고른 선수에게 기준 경기(그 예상이 쓴 '가장 최근 유효 경기')의 그 팀 실제 라인업(lineups kind actual:
API-Football grid "행:열"과 formation)에서 자리를 물려준다. 그 자리를 모두 알 때만 빈자리 대체 선수를 예비 후보와 함께 평소 자리로
다시 고른다(아래 '다시 고르기'). predicted_lineups.compute가 부른다.

자리
    남은 선수(kept)      기준 경기에서 선 grid 그대로
    대체 선수(filled)    뺀 선수(기준 경기 FPL 선발 중 남지 못한 선수)의 grid. 같은 포지션끼리 짝짓는다(lineup_rule이 같은 포지션으로만
                        채운다). 한 포지션에서 둘 이상 빠지면 대체 선수의 '평소 자리'와 빈 자리의 비용 합이 가장 작은 짝(12-07).
                        자리는 그 경기 안에서 정규화한 (앞뒤 y, 넓이 w, 좌우 x)다: y = (행 - 1) / (마지막 행 - 1),
                        x = (열 - 0.5) / 그 행 인원, w = |x - 0.5|(가운데 0, 좌우 무관). 평소 자리는 그 팀 이번 시즌 실제 라인업에서
                        선 자리의 항목별 평균이고, 넓이는 경기마다 구해 평균한다(좌우를 오가는 윙어가 가운데로 평균되지 않게).
                        비용 = 1·Δy² + 0.5·Δw² + 0.05·Δx²: 앞뒤(역할) > 넓이(가운데·측면) > 좌우. 좌우는 앞뒤·넓이가 같은 자리
                        (왼쪽·오른쪽 풀백 등)를 가르는 정도다. 기록이 없는 선수는 어느 자리든 비용 0이라, 같으면 후보 순
                        (candidate_key) ↔ grid (행, 열) 순의 첫 짝(기록이 없으면 먼저 뽑힌 선수가 뒤·왼쪽 자리)
    다시 고르기(12-12)   포지션마다 대체 선수 n명(출전 시간 순)과 예비 후보(Prediction.spares, lineup_rule.SPARES명)를 놓고
                        refill이 고른다. 평소 자리 인정은 그 팀 실제 라인업에서 grid가 있는 선발 REFILL_MIN_STARTS경기 이상.
                        대체 선수 중 평소 자리를 모르는 선수는 그대로 두고(판단 근거가 없다), 모르는 예비 후보는 고르지 않는다.
                        아는 선수끼리 n명을 골라 빈 자리 전체에 함께 배정한 비용(위 짝 비용, 모르는 선수 0)이 가장 작은 조합,
                        같으면 후보 순위가 앞선 조합. 그 비용이 대체 선수 그대로의 최소 비용보다 REFILL_MIN_GAIN 이상 작을 때만
                        바꾼다(줄이나 넓이가 어긋날 때만, 좌우 차이로는 안 바꾼다). 같은 포지션 빈 자리가 REFILL_MAX_OPEN보다
                        많으면 고르지 않는다. 고른 뒤 자리는 위 짝짓기 그대로. 바뀐 선수 슬롯은 badge를 다시 매기고 pick filled
    전부 아니면 없음     11명이고 11명 모두 grid가 정해지고 서로 다를 때만 grid와 기준 경기 formation(실제 행의 값 그대로)을 준다.
                        하나라도 못 정하면 grid는 모두 None, formation None(프론트가 줄 기준으로 그린다)이고 선수도 lineup_rule이
                        고른 그대로(출전 시간 순)다
    order               grid가 있으면 줄(FPL 포지션) 안 grid (행, 열) 순(실제 라인업 적재 api_football.slots와 같은 뜻),
                        없으면 lineup_rule대로 선수 id 순. line은 그대로 지금 FPL 포지션

실제 라인업 자리 → 선수: 슬롯 player_id, 없으면 슬롯 apifootball_id = players.apifootball_id인 선수. 두 자리가 같은 선수로 풀리면
그 선수는 못 찾은 것으로 둔다(추측으로 고르지 않는다).

못 정한 이유(Placement.reason): seasonTop(기준 경기 없음), short(11명을 못 채움), noActual(기준 경기 실제 라인업 없음),
unmatched(기준 경기 FPL 선발의 자리를 실제 라인업에서 못 찾음), noGrid(찾은 자리에 grid가 없거나 겹침),
ruleMismatch(포지션마다 뺀 선수 수와 대체 선수 수가 다름. lineup_rule은 같은 포지션으로만 채우므로 생기지 않는다: 생기면 선정 규칙과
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
# 다시 고르기(12-12, 로컬 백테스트: 1~14R 실제 선발로 빈자리 채우기만 재현, data/lineup-check-1212/refill-backtest.md).
# 선발 2경기: 3이면 리버풀 15R 뇨니(그때 선발 2경기, 둘 다 수비형)를 모르는 선수로 봐 고치지 못했다.
# 이득 0.04: 5줄 포메이션 줄 한 칸(0.0625)·같은 줄 가운데 ↔ 3명 줄 끝(0.5·(1/3)² ≈ 0.056)보다 작고 왼쪽 ↔ 오른쪽 윙
# (0.05·(2/3)² ≈ 0.022)보다 크다. 이득 하한이 없으면 적중이 늘지 않았고, 출전 시간 비율 조건은 이득만 깎았다.
# 빈 자리 5개 상한: 조합 C(6, 5) × 순열 5! = 720
REFILL_MIN_STARTS = 2
REFILL_MIN_GAIN = 0.04
REFILL_MAX_OPEN = 5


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
    refill_out: tuple = ()          # 다시 고르기로 빠진 대체 선수 player_id (id 순)
    refill_in: tuple = ()           # 다시 고르기로 들어온 예비 후보 player_id (id 순)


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


def usual_starts(history):
    """{player_id: 실제 라인업에서 grid("행:열")가 있는 경기 수}: usual_positions가 평균을 낸 경기 수."""
    counts = {}
    for lineup in history:
        for pid, grid in lineup.grids.items():
            if parse(grid) is not None:
                counts[pid] = counts.get(pid, 0) + 1
    return counts


def cost(usual, target):
    """평소 자리와 빈 자리(둘 다 spot)의 짝 비용: 항목별 차이 제곱에 ROLE·WIDTH·SIDE_WEIGHT를 곱한 합."""
    return (ROLE_WEIGHT * (usual[0] - target[0]) ** 2 + WIDTH_WEIGHT * (usual[1] - target[1]) ** 2
            + SIDE_WEIGHT * (usual[2] - target[2]) ** 2)


def pair(fillers, open_grids, usual, layout):
    """같은 포지션 대체 선수(후보 순) ↔ 빈 grid((행, 열) 순). {player_id: grid}.
    평소 자리와 빈 자리(spot)의 항목별 차이 제곱에 무게(ROLE·WIDTH·SIDE_WEIGHT)를 곱한 합이 가장 작은 순열,
    같으면 앞 순열(기록이 없으면 후보 순 ↔ (행, 열) 순)."""
    if len(fillers) == 1:
        return {fillers[0]: open_grids[0]}
    targets = [spot(g, layout) for g in open_grids]

    def total(perm):
        return round(sum(cost(usual[pid], targets[i]) for pid, i in zip(fillers, perm) if pid in usual), COST_DIGITS)

    best = min(itertools.permutations(range(len(fillers))), key=total)
    return {pid: open_grids[i] for pid, i in zip(fillers, best)}


def refill(fillers, spares, open_grids, usual, starts, layout):
    """같은 포지션 대체 선수 n명(후보 순) + 예비 후보(후보 순) → 고른 n명(후보 순). 모듈 머리말 '다시 고르기'."""
    n = len(fillers)
    if not spares or n > REFILL_MAX_OPEN:
        return list(fillers)
    candidates = list(fillers) + list(spares)
    known = {pid for pid in candidates if pid in usual and starts.get(pid, 0) >= REFILL_MIN_STARTS}
    fixed = [pid for pid in fillers if pid not in known]
    targets = [spot(g, layout) for g in open_grids]

    def best(pool):
        """pool(아는 선수)에서 n - len(fixed)명을 골라 fixed와 함께 배정. ((비용, 후보 순위), 고른 선수)."""
        found = None
        for combo in itertools.combinations(pool, n - len(fixed)):
            chosen = fixed + list(combo)
            least = min(round(sum(cost(usual[pid], targets[i]) for pid, i in zip(chosen, perm) if pid in known),
                              COST_DIGITS)
                        for perm in itertools.permutations(range(n)))
            key = (least, tuple(sorted(candidates.index(pid) for pid in chosen)))
            if found is None or key < found[0]:
                found = (key, chosen)
        return found

    kept = best([pid for pid in fillers if pid in known])
    chosen = best([pid for pid in candidates if pid in known])
    if round(kept[0][0] - chosen[0][0], COST_DIGITS) < REFILL_MIN_GAIN:
        return list(fillers)
    return sorted(chosen[1], key=candidates.index)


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
    usual = starts = None
    dropped, added = [], []
    for position in rule.LINES:
        open_grids = sorted((actual.grids[p] for p in removed if players[p].position == position), key=parse)
        group = sorted((p for p in fillers if players[p].position == position),
                       key=lambda p: rule.candidate_key(players[p]))
        if len(open_grids) != len(group):       # lineup_rule이면 같다(같은 포지션으로만 채움). 다르면 규칙과 어긋난 것
            return unplaced(REASON_RULE_MISMATCH)
        if not group:
            continue
        spares = prediction.spares.get(position, ())
        if usual is None and (len(group) > 1 or spares):
            usual, starts = usual_positions(history), usual_starts(history)
        if spares:
            chosen = refill(group, spares, open_grids, usual, starts, actual.layout)
            dropped += [p for p in group if p not in chosen]
            added += [p for p in chosen if p not in group]
            group = chosen
        grid_of.update(pair(group, open_grids, usual or {}, actual.layout))
    if len(grid_of) != rule.STARTERS or len(set(grid_of.values())) != rule.STARTERS:
        return unplaced(REASON_NO_GRID)
    chosen_slots = [s for s in prediction.slots if s["player_id"] not in dropped] + [
        {"player_id": pid, "line": players[pid].position, "order": 0, "badge": rule.badge(players[pid]),
         "grid": None, "pick": rule.PICK_FILLED} for pid in added]
    slots = []
    for line in rule.LINES:
        in_line = sorted((s for s in chosen_slots if s["line"] == line), key=lambda s: parse(grid_of[s["player_id"]]))
        for order, s in enumerate(in_line, start=1):
            slots.append({**s, "order": order, "grid": grid_of[s["player_id"]]})
    return Placement(tuple(slots), actual.formation, None, tuple(sorted(dropped)), tuple(sorted(added)))
