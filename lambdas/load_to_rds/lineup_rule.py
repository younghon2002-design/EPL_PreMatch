"""예상 선발 rule-v2 (PLAN 6-1, docs/intent/stage-5-players-lineups.md). 순수 파이썬이라 DB를 모른다.

rule-v1(11-26)에 lineup_grid의 '다시 고르기'(12-12)를 더한 것이 rule-v2다. 이 모듈의 몫은 그대로이고 예비 후보만 늘었다.

load_to_rds/predicted_lineups.py가 DB에서 입력을 읽어 predict()에 넘기고 결과를 lineups(kind = predicted)에 쓴다.

규칙 (팀 하나, 경기 하나)
    기준 11명   대상 킥오프 전에 끝난 그 팀 경기 중 가장 최근 '유효' 경기의 선발(player_match_stats.started, 그 경기
               당시 소속 team_id). 유효 = 선발 11명이고 지금 FPL 포지션으로 GKP가 1명(backend StartingXiCalculator와 같다)
    빼는 선수   지금 그 팀 소속이 아님(이적), status i·s·u·n, chance_of_playing_next가 있고 50 미만
    남기는 d    chance 50 이상이거나 null이면 남기고 badge "doubtful"
    빈자리     뺀 선수의 포지션에서 지금 그 팀·가용·아직 안 뽑힌 선수 중 출전 시간 순(아래 candidate_key).
               후보가 없으면 그 자리는 비운다(다른 포지션으로 채우지 않는다)
    예비 후보   빈자리가 있는 포지션마다 그다음 후보 SPARES명(같은 조건·같은 순서, Prediction.spares). 여기서는 뽑지 않는다:
               lineup_grid가 기준 경기 자리를 알 때 평소 자리가 빈자리에 훨씬 가까우면 대체 선수와 바꾼다(12-12)
    유효 경기 없음  GKP 1 + 4-3-3(StartingXiCalculator 기본 배치)을 같은 순서로. 후보 출전 시간이 모두 0이면 만들지 않는다
    notReady   가장 최근 끝난 경기에 그 팀 기록이 0행(fpl-history가 아직 안 옴). 결과는 그 전 유효 경기로 만들되 표시만 한다
               (예상 행이 이미 있으면 쓰지 않는 것은 predicted_lineups가 정한다)

슬롯 {player_id, line, order, badge, grid, pick}: line = 지금 FPL 포지션, order = 줄 안 player_id 순(1부터, 뜻 없음.
같은 11명이면 같은 목록이 되게), grid = None, pick = kept(직전 선발 유지)·filled(빈자리)·seasonTop(기록 없음).
이 모듈은 출전 시간 순으로 누구를 뽑는지와 예비 후보까지만 정한다. 자리(grid·order)와 formation은
load_to_rds/lineup_grid.py가 기준 경기 실제 라인업에서 물려받고(12-06), 자리를 모두 알 때는 빈자리 대체 선수를 예비 후보와
평소 자리로 다시 고른다(12-12).
"""

from dataclasses import dataclass, field
from datetime import datetime

METHOD = "rule-v2"                # 12-12 다시 고르기부터. 그 전 계산(고정된 행)은 rule-v1
LINES = ("GKP", "DEF", "MID", "FWD")
EXCLUDED_STATUSES = frozenset("isun")
DOUBTFUL_STATUS = "d"
MIN_CHANCE = 50
BADGE_DOUBTFUL = "doubtful"
STARTERS = 11
DEFAULT_CONFIG = {"GKP": 1, "DEF": 4, "MID": 3, "FWD": 3}   # backend StartingXiCalculator.DEFAULT_CONFIG 4-3-3
SPARES = 1                   # 빈자리가 있는 포지션마다 대체 선수 다음 후보 수 (12-12, 로컬 백테스트에서 2는 적중 +1 말고는 같고 바뀌는 경우만 늘었다)

PICK_KEPT = "kept"
PICK_FILLED = "filled"
PICK_SEASON_TOP = "seasonTop"
BASIS_PREVIOUS = "previous"
BASIS_SEASON_TOP = "seasonTop"


@dataclass(frozen=True)
class Player:
    player_id: int
    team_id: int                 # 지금 소속 (players.team_id)
    web_name: str
    position: str | None         # players.position
    status: str | None           # players.status
    chance: int | None           # players.chance_of_playing_next
    team_minutes: int = 0        # 지금 소속 팀으로 뛴 이번 시즌 출전 시간 합 (player_match_stats)
    minutes: int = 0             # FPL 시즌 누적 (players.minutes, 다른 팀 출전 포함)
    starts: int = 0              # players.starts


@dataclass(frozen=True)
class PastMatch:
    """그 팀의 끝난 경기 하나. rows = 그 팀 소속 player_match_stats 행 수(0이면 기록이 아직 없음)."""
    match_id: int
    kickoff_at: datetime
    starters: frozenset          # 그 팀 선발 player_id
    rows: int


@dataclass(frozen=True)
class Prediction:
    slots: tuple                 # 슬롯 dict, 줄(GKP→FWD) → order 순
    basis: str | None            # previous | seasonTop | None(만들지 못함)
    basis_match_id: int | None
    gap: int | None              # 기준 경기가 가장 최근 끝난 경기에서 몇 경기 전인지 (0 = 가장 최근)
    not_ready: bool = False
    short: dict = field(default_factory=dict)   # 채우지 못한 자리 {포지션: 수}
    reason: str | None = None    # 슬롯이 없을 때 이유: noMinutes | noPlayers
    spares: dict = field(default_factory=dict)  # 빈자리 포지션 → 대체 선수 다음 후보 player_id(candidate_key 순, SPARES명까지)


def available(player, team_id):
    if player.team_id != team_id or player.status in EXCLUDED_STATUSES:
        return False
    return player.chance is None or player.chance >= MIN_CHANCE


def badge(player):
    return BADGE_DOUBTFUL if player.status == DOUBTFUL_STATUS else None


def candidate_key(player):
    """빈자리·기본 배치 후보 순서: 그 팀 출전 시간 → FPL 누적 출전 시간 → 선발 수(모두 많은 순) → 이름 → id."""
    return (-player.team_minutes, -player.minutes, -player.starts, player.web_name, player.player_id)


def is_valid(match, players):
    """선발 11명이고 모두 지금 포지션을 알며 GKP가 1명."""
    if len(match.starters) != STARTERS:
        return False
    positions = [players[pid].position if pid in players else None for pid in match.starters]
    return all(p in LINES for p in positions) and positions.count("GKP") == 1


def _slots(picked, players):
    """picked = {player_id: pick}. 줄마다 player_id 순으로 order를 매긴다."""
    by_line = {line: [] for line in LINES}
    for pid in picked:
        by_line[players[pid].position].append(pid)
    slots = []
    for line in LINES:
        for order, pid in enumerate(sorted(by_line[line]), start=1):
            slots.append({"player_id": pid, "line": line, "order": order, "badge": badge(players[pid]),
                          "grid": None, "pick": picked[pid]})
    return tuple(slots)


def predict(team_id, past_matches, players):
    """past_matches: 그 팀의 대상 킥오프 전 끝난 경기(순서 무관). players: {player_id: Player}
    (그 팀 지금 소속 선수 + 과거 선발에 나온 선수)."""
    past = sorted(past_matches, key=lambda m: (m.kickoff_at, m.match_id), reverse=True)
    not_ready = bool(past) and past[0].rows == 0
    pool = sorted((p for p in players.values() if p.position in LINES and available(p, team_id)), key=candidate_key)
    for gap, match in enumerate(past):
        if is_valid(match, players):
            return _from_previous(team_id, match, gap, not_ready, pool, players)
    return _season_top(pool, not_ready, players)


def _from_previous(team_id, match, gap, not_ready, pool, players):
    picked = {pid: PICK_KEPT for pid in match.starters if available(players[pid], team_id)}
    vacancies = sorted((players[pid].position for pid in match.starters if pid not in picked), key=LINES.index)
    short = {}
    for position in vacancies:
        candidate = next((p for p in pool if p.position == position and p.player_id not in picked), None)
        if candidate is None:
            short[position] = short.get(position, 0) + 1
        else:
            picked[candidate.player_id] = PICK_FILLED
    spares = {}
    for position in dict.fromkeys(vacancies):
        following = tuple(p.player_id for p in pool if p.position == position and p.player_id not in picked)[:SPARES]
        if following:
            spares[position] = following
    return Prediction(_slots(picked, players), BASIS_PREVIOUS, match.match_id, gap, not_ready, short, spares=spares)


def _season_top(pool, not_ready, players):
    if not pool:
        return Prediction((), None, None, None, not_ready, reason="noPlayers")
    if all(p.team_minutes == 0 and p.minutes == 0 for p in pool):
        return Prediction((), None, None, None, not_ready, reason="noMinutes")
    picked, short = {}, {}
    for line in LINES:
        chosen = [p for p in pool if p.position == line][:DEFAULT_CONFIG[line]]
        picked.update((p.player_id, PICK_SEASON_TOP) for p in chosen)
        if len(chosen) < DEFAULT_CONFIG[line]:
            short[line] = DEFAULT_CONFIG[line] - len(chosen)
    return Prediction(_slots(picked, players), BASIS_SEASON_TOP, None, None, not_ready, short)
