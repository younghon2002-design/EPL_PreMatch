"""fpl-best-xi → best_xi_rounds, best_xi_players (V17, docs/intent/stage-best-xi-ratings.md).

원본은 collect_fpl_history가 만든 누적 스냅숏이다: 그 시즌에 저장한 라운드가 모두 들어 있어 가장 새 원본 하나만
적재하면 된다(pending SNAPSHOT_SOURCES). 시즌은 묶음의 season(수집이 '같은 시즌'을 판단한 값, 2000~2100 정수가 아니면
ParseError)이다. 라운드마다

    INSERT INTO best_xi_rounds ... ON CONFLICT (season, round) DO NOTHING RETURNING round

로 새로 들어간 라운드만 11명을 넣는다. 이미 있는 라운드는 alreadyStored(예상된 건너뛰기)로 세고 아무것도 바꾸지 않는다.
한 번 넣으면 고정이다(의도 3): 이 모듈에는 UPDATE 문이 없고, epl_loader는 두 표의 UPDATE 권한도 없다
(infra/sql/loader-role.sql). 포지션·팀·점수·FPL code는 수집 때 남긴 선정 당시 값(스냅숏)이다.

라운드 검사 (어긋나면 그 라운드만 건너뛴다. 예상 밖이라 partial이다):
    badRound       라운드 번호·event·마감 시각·응답 시각이 없거나 다르다
    notChecked     라운드가 finished·data_checked가 아니다 (수집 함수가 거르므로 보통 없다)
    badTeam        응답 모양(11명, slot 1~11, element 중복), 스냅숏(element_type 1~4·code·team), 포메이션
                   (GKP 1, DEF 3~5, MID 2~5, FWD 1~3)이 다르다
    unknownPlayer  12명(11 + top_player) 가운데 players에 없는 선수가 있다 (fpl-bootstrap 적재 전)
    unknownTeam    선정 당시 FPL 팀이 teams.fpl_id에 없다
다시 시도되는 것은 DB 상태 때문인 unknownPlayer·unknownTeam뿐이다: 다음 원본(누적이라 같은 라운드가 또 들어 있다)
적재 때 다시 본다. 다음 원본은 새 확정 라운드가 생겨야 만들어진다. badRound·notChecked·badTeam은 원본 내용 때문이고
수집이 저장한 라운드를 그대로 옮기므로 다음 원본에서도 같다(그 라운드는 저장되지 않은 채 남는다).
upserted는 새로 넣은 라운드 수다. details.bestXiRounds = {new, alreadyStored, skipped: {라운드: 이유}}
(collection_runs.details에도 남는다).
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from common import fpl as fpl_common
from common import storage
from load_to_rds.base import LoadResult, ParseError, Rows, as_utc, counters_of
from load_to_rds.fpl import POSITIONS, _fpl_team_map

SOURCE = "fpl-best-xi"
COLLECTOR = "collect-fpl-history"
MAX_ROUND = 38
MIN_SEASON, MAX_SEASON = 2000, 2100
# FPL 팀 규칙의 포메이션 범위 (베스트 11도 이 안에서 고른다)
FORMATION = {"GKP": (1, 1), "DEF": (3, 5), "MID": (2, 5), "FWD": (1, 3)}


@dataclass(frozen=True)
class SlotRow:
    slot: int           # FPL position (화면 자리 순서 1~11)
    player_id: int
    fpl_code: int
    position: str       # 선정 당시
    fpl_team_id: int    # 선정 당시
    points: int


@dataclass(frozen=True)
class RoundRow:
    season: int
    round: int
    deadline_at: datetime
    fetched_at: datetime
    top_player_id: int
    top_player_fpl_code: int
    top_points: int
    players: tuple      # SlotRow 11개, slot 순


class _Skip(Exception):
    """이 라운드를 건너뛰는 이유(args[0])."""


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def read(store, key):
    """묶음과 그 키 (best_xi_rounds.source_key에 남긴다)."""
    return {"key": key, "bundle": storage.load_raw(store, key)}


def _snapshot(elements, element_id):
    """선정 당시 {element_type, code, team}. 모양이 다르면 badTeam."""
    snap = elements.get(str(element_id))
    if (not isinstance(snap, dict) or not all(_is_int(snap.get(k)) for k in ("element_type", "code", "team"))
            or snap["element_type"] not in POSITIONS):
        raise _Skip("badTeam")
    return snap


def _parse_round(season, round_key, entry):
    if not isinstance(entry, dict) or not isinstance(entry.get("event"), dict):
        raise _Skip("badRound")
    event = entry["event"]
    if not round_key.isdigit() or not 1 <= int(round_key) <= MAX_ROUND or event.get("id") != int(round_key):
        raise _Skip("badRound")
    if event.get("finished") is not True or event.get("data_checked") is not True:
        raise _Skip("notChecked")
    try:
        deadline_at = as_utc(event.get("deadline_time"), "deadline_time")
        fetched_at = as_utc(entry.get("fetchedAt"), "fetchedAt")
    except ParseError:
        raise _Skip("badRound") from None
    if deadline_at is None or fetched_at is None:
        raise _Skip("badRound")
    body = entry.get("dreamTeam")
    if fpl_common.dream_team_problem(body) is not None:
        raise _Skip("badTeam")
    elements = entry.get("elements") if isinstance(entry.get("elements"), dict) else {}
    slots = []
    for pick in sorted(body["team"], key=lambda p: p["position"]):
        snap = _snapshot(elements, pick["element"])
        slots.append(SlotRow(pick["position"], pick["element"], snap["code"], POSITIONS[snap["element_type"]],
                             snap["team"], pick["points"]))
    counts = Counter(s.position for s in slots)
    if any(not low <= counts[position] <= high for position, (low, high) in FORMATION.items()):
        raise _Skip("badTeam")
    top = body["top_player"]
    return RoundRow(season, int(round_key), deadline_at, fetched_at, top["id"],
                    _snapshot(elements, top["id"])["code"], top["points"], tuple(slots))


def parse(payload):
    bundle = payload["bundle"]
    if not isinstance(bundle, dict) or not isinstance(bundle.get("rounds"), dict):
        raise ParseError("fpl-best-xi bundle has no rounds object")
    season = bundle.get("season")
    if not _is_int(season) or not MIN_SEASON <= season <= MAX_SEASON:
        raise ParseError(f"fpl-best-xi bundle season must be an integer {MIN_SEASON}..{MAX_SEASON}, got {season!r}")
    rows, skipped, skipped_rounds = [], {}, {}
    for round_key, entry in bundle["rounds"].items():
        try:
            rows.append(_parse_round(season, round_key, entry))
        except _Skip as skip:
            reason = skip.args[0]
            skipped[reason] = skipped.get(reason, 0) + 1
            skipped_rounds[round_key] = reason
    out = Rows(sorted(rows, key=lambda r: (r.season, r.round)), skipped=skipped,
               collector_run=bundle.get("run"))
    out.source_key = payload["key"]
    out.skipped_rounds = skipped_rounds
    return out


INSERT_ROUND = """
INSERT INTO best_xi_rounds (season, round, top_player_id, top_player_fpl_code, top_points, deadline_at, fetched_at,
                            source_key)
VALUES (:season, :round, :top_player_id, :top_player_fpl_code, :top_points, :deadline_at, :fetched_at, :source_key)
ON CONFLICT (season, round) DO NOTHING
RETURNING round
"""

INSERT_PLAYER = """
INSERT INTO best_xi_players (season, round, slot, player_id, fpl_code, position, team_id, points)
VALUES (:season, :round, :slot, :player_id, :fpl_code, :position, :team_id, :points)
"""


def upsert(con, rows):
    skipped, warnings = counters_of(rows)
    skipped_rounds = dict(getattr(rows, "skipped_rounds", {}))
    teams = _fpl_team_map(con)
    player_ids = sorted({p.player_id for r in rows for p in r.players} | {r.top_player_id for r in rows})
    known = {r[0] for r in con.run("SELECT player_id FROM players WHERE player_id = ANY(CAST(:ids AS integer[]))",
                                   ids=player_ids)} if player_ids else set()
    new, already = [], []
    for row in rows:
        if any(p.player_id not in known for p in row.players) or row.top_player_id not in known:
            reason = "unknownPlayer"
        elif any(p.fpl_team_id not in teams for p in row.players):
            reason = "unknownTeam"
        elif not con.run(INSERT_ROUND, season=row.season, round=row.round, top_player_id=row.top_player_id,
                         top_player_fpl_code=row.top_player_fpl_code, top_points=row.top_points,
                         deadline_at=row.deadline_at, fetched_at=row.fetched_at, source_key=rows.source_key):
            reason = "alreadyStored"   # 저장된 라운드는 고정: 다른 값이 와도 바꾸지 않는다
        else:
            for p in row.players:
                con.run(INSERT_PLAYER, season=row.season, round=row.round, slot=p.slot, player_id=p.player_id,
                        fpl_code=p.fpl_code, position=p.position, team_id=teams[p.fpl_team_id], points=p.points)
            new.append(row.round)
            continue
        skipped.add(reason)
        if reason == "alreadyStored":
            already.append(row.round)
        else:
            skipped_rounds[str(row.round)] = reason
    details = {"bestXiRounds": {"new": new, "alreadyStored": len(already),
                                "skipped": dict(sorted(skipped_rounds.items(), key=lambda item: item[0].zfill(3)))}}
    return LoadResult(len(new), skipped.counts, warnings.counts, details)
