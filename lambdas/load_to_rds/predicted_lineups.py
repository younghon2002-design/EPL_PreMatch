"""예상 선발을 DB에 쓴다: lineups(kind = predicted, method = lineup_rule.METHOD rule-v2, 12-12 전 rule-v1), 공식·실제 행의 hit_count,
collection_runs(source predicted-lineups). 누구를 뽑는지는 load_to_rds/lineup_rule.py(출전 시간 순과 예비 후보), 자리(grid·order)와
formation은 load_to_rds/lineup_grid.py(기준 경기 실제 라인업에서 물려받기 12-06, 자리를 모두 알면 빈자리 대체 선수를 평소 자리로
다시 고르기 12-12). 둘 다 순수 파이썬.

load_to_rds가 적재를 커밋한 뒤 같은 실행에서 Elo 다음에 부른다(handler.AFTER_LOAD_STEPS). 수동은 {"mode": "lineups"}.

대상 (경기, 팀) — 읽기·쓰기·decide가 같은 조건(TARGET_CONDITION)을 쓴다
    이번 시즌(max(matches.season)) SCHEDULED·TIMED이고 쓰는 순간 kickoff_at > clock_timestamp()
    그 (경기, 팀)에 official·actual 행이 없다(공식 선발이 오거나 킥오프가 지나면 고정: 공식 발표 뒤에 고쳐진 FPL 상태가
        예상에 섞여 적중 수가 부풀지 않게. 공식이 먼저 들어온 경기는 예상 없이 2단계)
    킥오프가 WINDOW_DAYS(7일) 안이거나, 그 팀 예상 행이 이미 있다(창 밖으로 밀린 경기의 예상이 낡은 채 남지 않게)
    그 팀 players가 있다
    연기·중단·취소된 경기와 고정된 행은 쓰지도 덮지도 않는다(있던 행은 그대로)

쓰기 (한 트랜잭션, 적재와 같은 advisory 잠금)
    lineups     슬롯 jsonb·method·formation이 모두 같으면 덮지 않는다(같은 입력 → 같은 행, 다시 돌려도 행이 늘지 않음).
                formation은 lineup_grid가 11명 자리를 모두 정했을 때만 기준 경기 실제 라인업 값, 아니면 NULL.
                fetched_at = 그 값을 낸 계산의 시각(트랜잭션 시작 now()). 슬롯이 없으면(noMinutes·noPlayers) 쓰지 않는다.
                notReady(직전 끝난 경기의 fpl-history가 아직 없음)이고 예상 행이 이미 있으면 그대로 둔다. 다만 그 경기 킥오프가
                NOT_READY_HOURS(48시간)보다 오래됐으면 기록이 오지 않는 것으로 보고 그 전 유효 경기로 다시 계산한다
                (기록이 끝내 빠진 경기 때문에 예상이 첫 계산에 멈추지 않게)
    hit_count   official·actual 행 중 같은 (경기, 팀) predicted가 있는 것: 두 목록에 모두 있는 null 아닌 player_id 수.
                값이 같으면 쓰지 않고 fetched_at은 건드리지 않는다(api_football.UPSERT_LINEUP의 순서 비교용). 창으로
                좁히지 않는다(실제 선발은 킥오프 뒤에 온다). 공식·실제가 다시 적재돼 선수가 바뀌면 그 적재 뒤 이 단계가 고친다

언제 계산하나 (decide, elo_baseline과 같은 모양). mode lineups(수동)는 항상. 그 밖에는:
    1. 실패 반복 억제: 마지막 실행이 failed(또는 STALE_RUNNING_MINUTES 넘은 running)이고 BACKOFF_MINUTES 안에 시작했고
       그 뒤 끝난 입력 적재가 없으면 건너뛴다. STALE 안의 running이면 다른 실행이 계산 중이라 건너뛴다
    2. 입력 적재(INPUT_SOURCES, 끝까지 돈 적재, 넣은 행 > 0)가 마지막 성공한 계산보다 늦게 끝남
    3. 예상 행이 없는 대상 (경기, 팀)이 있음(시간이 지나 7일 창에 새로 들어온 경기)

기록: status는 success·failed만 쓴다. 11명을 못 채움·notReady·seasonTop 같은 정상 상황은 details에만 둔다.
details.grid = {placed: 자리를 물려받은 (경기, 팀) 수, notPlaced: {이유: 수}, viaApiId·unresolved: 대상마다 기준 경기 실제
라인업에서 players.apifootball_id로 찾은 자리 수·누구인지 못 찾은 자리 수의 합, refilled: 빈자리 대체 선수를 평소 자리로 다시
고른 (경기, 팀) 수(12-12), teams: viaApiId·unresolved 중 하나라도 0보다 큰 대상 {matchId, teamId, viaApiId, unresolved}(상한 있음)},
gridMissing = 못 정한 (경기, 팀)과 이유(상한 있음), refills = 다시 고른 (경기, 팀)과 빠진·들어온 선수 {matchId, teamId, out, in}
(상한 있음).
details에는 key·skippedBy를 넣지 않는다(pending·elo_baseline·backend LastRunQuery가 이 키로 적재 행을 가려낸다).
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from common import db, runs
from load_to_rds import lineup_grid as grid
from load_to_rds import lineup_rule as rule

log = logging.getLogger(__name__)

SOURCE = "predicted-lineups"                # collection_runs.source
# api-football-squads(선수 정보)는 players.apifootball_id를 채워 실제 라인업 자리의 짝을 늘린다(lineup_grid)
INPUT_SOURCES = ("fpl-bootstrap", "fpl-history", "football-data-matches", "api-football-fixtures",
                 "api-football-lineups", "api-football-squads")
WINDOW_DAYS = 7
BACKOFF_MINUTES = 60
STALE_RUNNING_MINUTES = 15                  # pending.STALE_RUNNING_MINUTES와 같다
MIN_SECONDS = 20                            # Lambda 남은 시간이 이보다 적으면 시작하지 않는다(다음 실행이 이어 받음)
MAX_ERROR_LENGTH = 300
MAX_DETAIL_ITEMS = 40                       # details의 경기별 목록(short·notReady·skipped·grid.teams·gridMissing·refills) 상한
NOT_READY_HOURS = 48                        # 직전 경기 fpl-history를 기다리는 최대 시간 (킥오프 기준)

# 대상 (경기 m, 팀 :team 자리). {team}에 팀 id 식을 넣어 쓴다
TARGET_CONDITION = """
    m.season = (SELECT max(season) FROM matches)
    AND m.status IN ('SCHEDULED', 'TIMED')
    AND m.kickoff_at > clock_timestamp()
    AND {team} IN (m.home_team_id, m.away_team_id)
    AND NOT EXISTS (SELECT 1 FROM lineups f WHERE f.match_id = m.match_id AND f.team_id = {team}
                    AND f.kind IN ('official', 'actual'))
    AND (m.kickoff_at <= clock_timestamp() + make_interval(days => :window_days)
         OR EXISTS (SELECT 1 FROM lineups e WHERE e.match_id = m.match_id AND e.team_id = {team} AND e.kind = 'predicted'))
    AND EXISTS (SELECT 1 FROM players pl WHERE pl.team_id = {team})
"""

READ_TARGETS = """
SELECT m.match_id, t.team_id, m.kickoff_at,
       EXISTS (SELECT 1 FROM lineups e WHERE e.match_id = m.match_id AND e.team_id = t.team_id AND e.kind = 'predicted')
FROM matches m CROSS JOIN LATERAL (VALUES (m.home_team_id), (m.away_team_id)) AS t (team_id)
WHERE """ + TARGET_CONDITION.format(team="t.team_id") + """
ORDER BY m.kickoff_at, m.match_id, t.team_id
"""

# 대상 팀의 이번 시즌 끝난 경기마다 그 팀 소속 기록 수와 선발 선수
READ_PAST = """
SELECT t.team_id, m.match_id, m.kickoff_at, count(s.player_id),
       coalesce(array_agg(s.player_id ORDER BY s.player_id) FILTER (WHERE s.started), CAST('{}' AS integer[]))
FROM matches m CROSS JOIN LATERAL (VALUES (m.home_team_id), (m.away_team_id)) AS t (team_id)
LEFT JOIN player_match_stats s ON s.match_id = m.match_id AND s.team_id = t.team_id
WHERE m.season = (SELECT max(season) FROM matches) AND m.status = 'FINISHED'
  AND t.team_id = ANY(CAST(:teams AS integer[]))
GROUP BY t.team_id, m.match_id, m.kickoff_at
"""

READ_PLAYERS = """
SELECT player_id, team_id, web_name, position, status, chance_of_playing_next, minutes, starts FROM players
WHERE team_id = ANY(CAST(:teams AS integer[])) OR player_id = ANY(CAST(:ids AS integer[]))
"""

# 대상 팀의 이번 시즌 끝난 경기 실제 라인업(API-Football, 자리 물려받기). 그 팀 행만이라 이적 전 팀 경기는 없다
READ_ACTUAL = """
SELECT l.team_id, l.match_id, l.formation, l.players
FROM lineups l JOIN matches m ON m.match_id = l.match_id
WHERE l.kind = 'actual' AND m.season = (SELECT max(season) FROM matches) AND m.status = 'FINISHED'
  AND l.team_id = ANY(CAST(:teams AS integer[]))
"""

# 실제 라인업 자리의 player_id가 비었을 때 쓰는 짝 (적재·선수 정보가 저장한 players.apifootball_id)
READ_LINKS = "SELECT apifootball_id, player_id FROM players WHERE apifootball_id IS NOT NULL"

# 지금 소속 팀으로 뛴 이번 시즌 출전 시간 합 (backend StartingXiCalculator의 선수별 합과 같은 기준)
READ_TEAM_MINUTES = """
SELECT s.team_id, s.player_id, sum(s.minutes) FROM player_match_stats s JOIN matches m ON m.match_id = s.match_id
WHERE m.season = (SELECT max(season) FROM matches) AND s.team_id = ANY(CAST(:teams AS integer[]))
GROUP BY s.team_id, s.player_id
"""

UPSERT = """
INSERT INTO lineups (match_id, team_id, kind, formation, players, method, hit_count, fetched_at)
SELECT v.match_id, v.team_id, 'predicted', v.formation, CAST(v.players AS jsonb), :method, NULL, now()
FROM unnest(CAST(:match_ids AS integer[]), CAST(:team_ids AS integer[]), CAST(:players AS text[]),
            CAST(:formations AS text[])) AS v (match_id, team_id, players, formation)
JOIN matches m ON m.match_id = v.match_id
WHERE """ + TARGET_CONDITION.format(team="v.team_id") + """
ON CONFLICT (match_id, team_id, kind) DO UPDATE SET players = EXCLUDED.players, method = EXCLUDED.method,
    formation = EXCLUDED.formation, fetched_at = EXCLUDED.fetched_at
WHERE (lineups.players, lineups.method, lineups.formation)
      IS DISTINCT FROM (EXCLUDED.players, EXCLUDED.method, EXCLUDED.formation)
RETURNING match_id, team_id
"""

COUNT_WRITABLE = """
SELECT count(*) FROM unnest(CAST(:match_ids AS integer[]), CAST(:team_ids AS integer[])) AS v (match_id, team_id)
JOIN matches m ON m.match_id = v.match_id
WHERE """ + TARGET_CONDITION.format(team="v.team_id")

# 공식·실제 행의 적중 수: 예상 선발에도 있던 (null 아닌) 선수 수
UPDATE_HIT_COUNT = """
UPDATE lineups l SET hit_count = h.hits
FROM (
    SELECT o.match_id, o.team_id, o.kind,
           (SELECT count(DISTINCT (e->>'player_id')::int) FROM jsonb_array_elements(o.players) e
            WHERE e->>'player_id' IS NOT NULL
              AND (e->>'player_id')::int IN (SELECT (q->>'player_id')::int FROM jsonb_array_elements(p.players) q
                                             WHERE q->>'player_id' IS NOT NULL)) AS hits
    FROM lineups o JOIN lineups p ON p.match_id = o.match_id AND p.team_id = o.team_id AND p.kind = 'predicted'
    WHERE o.kind IN ('official', 'actual')
) h
WHERE l.match_id = h.match_id AND l.team_id = h.team_id AND l.kind = h.kind AND l.hit_count IS DISTINCT FROM h.hits
RETURNING l.match_id, l.team_id, l.kind, l.hit_count
"""


@dataclass(frozen=True)
class Target:
    match_id: int
    team_id: int
    kickoff_at: datetime
    has_row: bool


@dataclass
class Inputs:
    now: datetime                           # DB 시계 (트랜잭션 시작)
    targets: list
    past: dict                              # team_id → [lineup_rule.PastMatch]
    players: dict                           # player_id → lineup_rule.Player
    actual: dict = field(default_factory=dict)  # (team_id, match_id) → lineup_grid.ActualLineup


@dataclass
class Plan:
    rows: list                              # (match_id, team_id, slots json, formation 또는 None)
    details: dict


def read_inputs(con):
    now = con.run("SELECT now()")[0][0]
    targets = [Target(*r) for r in con.run(READ_TARGETS, window_days=WINDOW_DAYS)]
    teams = sorted({t.team_id for t in targets})
    past = {}
    if teams:
        for team_id, match_id, kickoff_at, rows, starters in con.run(READ_PAST, teams=teams):
            past.setdefault(team_id, []).append(rule.PastMatch(match_id, kickoff_at, frozenset(starters), rows))
    starter_ids = sorted({pid for matches in past.values() for m in matches for pid in m.starters})
    team_minutes = {(team_id, pid): int(total) for team_id, pid, total in con.run(READ_TEAM_MINUTES, teams=teams)} \
        if teams else {}
    players = {}
    if teams:
        for pid, team_id, web_name, position, status, chance, minutes, starts in con.run(
                READ_PLAYERS, teams=teams, ids=starter_ids):
            players[pid] = rule.Player(pid, team_id, web_name, position, status, chance,
                                       team_minutes.get((team_id, pid), 0), minutes or 0, starts or 0)
    actual = {}
    if teams:
        api_to_player = dict(con.run(READ_LINKS))
        for team_id, match_id, formation, slots in con.run(READ_ACTUAL, teams=teams):
            actual[(team_id, match_id)] = grid.resolve(match_id, formation, slots or [], api_to_player)
    return Inputs(now, targets, past, players, actual)


def place(inputs, target, past, prediction):
    """예상 하나에 기준 경기 실제 라인업의 자리를 붙인다 (lineup_grid.place). past = 그 대상 킥오프 전 끝난 경기.
    (lineup_grid.Placement, 기준 경기 실제 라인업 ActualLineup 또는 None)을 돌려준다."""
    basis = next((m for m in past if m.match_id == prediction.basis_match_id), None)
    in_order = sorted(past, key=lambda m: (m.kickoff_at, m.match_id))
    history = [inputs.actual[(target.team_id, m.match_id)] for m in in_order
               if (target.team_id, m.match_id) in inputs.actual]
    actual = inputs.actual.get((target.team_id, prediction.basis_match_id))
    placement = grid.place(prediction, basis.starters if basis else frozenset(), actual, history, inputs.players)
    return placement, actual


def compute(inputs):
    rows = []
    not_ready, skipped, short, grid_missing = [], {}, [], []
    waiting = timedelta(hours=NOT_READY_HOURS)
    basis = {rule.BASIS_PREVIOUS: 0, rule.BASIS_SEASON_TOP: 0, "gapMax": 0}
    placed = {"placed": 0, "notPlaced": {}, "viaApiId": 0, "unresolved": 0, "refilled": 0}
    lookups = []                            # 기준 경기 실제 라인업 자리 짝: apifootball_id로 찾음·못 찾음이 있는 대상
    refills = []                            # 빈자리 대체 선수를 다시 고른 대상
    for t in inputs.targets:
        past = [m for m in inputs.past.get(t.team_id, []) if m.kickoff_at < t.kickoff_at]
        p = rule.predict(t.team_id, past, inputs.players)
        where = {"matchId": t.match_id, "teamId": t.team_id}
        if not p.slots:
            skipped[p.reason] = skipped.get(p.reason, 0) + 1
            continue
        if p.not_ready and t.has_row and max(m.kickoff_at for m in past) >= inputs.now - waiting:
            not_ready.append(where)
            continue
        basis[p.basis] += 1
        if p.gap:
            basis["gapMax"] = max(basis["gapMax"], p.gap)
        if p.short:
            short.append({**where, "short": p.short})
        spot, actual = place(inputs, t, past, p)
        if spot.reason is None:
            placed["placed"] += 1
            if spot.refill_in:
                placed["refilled"] += 1
                refills.append({**where, "out": list(spot.refill_out), "in": list(spot.refill_in)})
        else:
            placed["notPlaced"][spot.reason] = placed["notPlaced"].get(spot.reason, 0) + 1
            grid_missing.append({**where, "reason": spot.reason})
            if spot.reason == grid.REASON_RULE_MISMATCH:
                log.warning("predicted lineup %s: %s fillers do not match the removed positions", where, rule.METHOD)
        if actual is not None and (actual.via_api_id or actual.unresolved):
            placed["viaApiId"] += actual.via_api_id
            placed["unresolved"] += actual.unresolved
            lookups.append({**where, "viaApiId": actual.via_api_id, "unresolved": actual.unresolved})
        rows.append((t.match_id, t.team_id, json.dumps(list(spot.slots), sort_keys=True), spot.formation))
    details = {"targets": len(inputs.targets), "basis": basis, "notReady": not_ready[:MAX_DETAIL_ITEMS],
               "skipped": skipped, "short": short[:MAX_DETAIL_ITEMS],
               "grid": {**placed, "teams": lookups[:MAX_DETAIL_ITEMS]},
               "gridMissing": grid_missing[:MAX_DETAIL_ITEMS], "refills": refills[:MAX_DETAIL_ITEMS]}
    return Plan(rows, details)


def write(con, plan):
    match_ids = [r[0] for r in plan.rows]
    team_ids = [r[1] for r in plan.rows]
    written = writable = 0
    if plan.rows:
        writable = con.run(COUNT_WRITABLE, match_ids=match_ids, team_ids=team_ids, window_days=WINDOW_DAYS)[0][0]
        written = len(con.run(UPSERT, method=rule.METHOD, match_ids=match_ids, team_ids=team_ids,
                              players=[r[2] for r in plan.rows], formations=[r[3] for r in plan.rows],
                              window_days=WINDOW_DAYS))
    hits = con.run(UPDATE_HIT_COUNT)
    return {"lineups": {"written": written, "unchanged": writable - written, "notWritten": len(plan.rows) - writable},
            "hitCount": {"updated": len(hits)}}


# 언제 계산하나

@dataclass(frozen=True)
class LastRun:
    status: str
    started_at: datetime
    stale: bool                             # running인데 STALE_RUNNING_MINUTES보다 오래됨
    recent: bool                            # BACKOFF_MINUTES 안에 시작


@dataclass(frozen=True)
class State:
    last_inputs: datetime | None            # 입력 적재가 끝난 가장 늦은 시각
    last_success: datetime | None           # 마지막 성공한 계산의 시작 시각
    last_run: LastRun | None
    missing: bool                           # 예상 행이 없는 대상 (경기, 팀)이 있음


MISSING = """
SELECT EXISTS (
    SELECT 1 FROM matches m CROSS JOIN LATERAL (VALUES (m.home_team_id), (m.away_team_id)) AS t (team_id)
    WHERE """ + TARGET_CONDITION.format(team="t.team_id") + """
      AND NOT EXISTS (SELECT 1 FROM lineups x WHERE x.match_id = m.match_id AND x.team_id = t.team_id
                      AND x.kind = 'predicted'))
"""


def read_state(con):
    patterns = [f"raw/{s}/%" for s in INPUT_SOURCES]
    last_inputs = con.run(
        "SELECT max(finished_at) FROM collection_runs WHERE status IN ('success', 'partial') AND item_count > 0 "
        "AND details ? 'skippedBy' AND details->>'key' LIKE ANY(CAST(:patterns AS text[]))", patterns=patterns)[0][0]
    last_success = con.run("SELECT max(started_at) FROM collection_runs WHERE source = :source AND status = 'success'",
                           source=SOURCE)[0][0]
    rows = con.run(
        "SELECT status, started_at, started_at < now() - make_interval(mins => :stale), "
        "started_at > now() - make_interval(mins => :backoff) "
        "FROM collection_runs WHERE source = :source ORDER BY run_id DESC LIMIT 1",
        source=SOURCE, stale=STALE_RUNNING_MINUTES, backoff=BACKOFF_MINUTES)
    last_run = LastRun(*rows[0]) if rows else None
    missing = con.run(MISSING, window_days=WINDOW_DAYS)[0][0]
    return State(last_inputs, last_success, last_run, bool(missing))


def decide(state):
    """(trigger, None) 계산한다 / (None, 건너뛰는 이유). 이유가 None이면 할 일이 없는 것."""
    last = state.last_run
    newer_inputs = state.last_inputs is not None
    if last is not None:
        if last.status == "running" and not last.stale:
            return None, "inProgress"
        failed = last.status == "failed" or (last.status == "running" and last.stale)
        if failed and last.recent and not (newer_inputs and state.last_inputs > last.started_at):
            return None, "recentFailure"
    if newer_inputs and (state.last_success is None or state.last_inputs > state.last_success):
        return "newInputs", None
    if state.missing:
        return "missingLineups", None
    return None, None


def remaining_seconds(context):
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    return None if remaining is None else remaining() / 1000


def maybe_run(con, *, lock_id, forced=False, context=None):
    """적재 뒤 한 번 부른다. 결과 dict: status success·failed·skipped(reason) 또는 None(할 일 없음)."""
    if forced:
        return run(con, "manual", lock_id)
    left = remaining_seconds(context)
    if left is not None and left < MIN_SECONDS:
        log.warning("predicted_lineups not started: %.0fs left (needs %ds); the next run picks it up", left,
                    MIN_SECONDS)
        return {"status": "skipped", "reason": "timeLeft"}
    trigger, reason = decide(read_state(con))
    if trigger is None:
        return None if reason is None else {"status": "skipped", "reason": reason}
    return run(con, trigger, lock_id)


def run(con, trigger, lock_id):
    run_id = runs.start(con, SOURCE, {"trigger": trigger})
    try:
        with db.transaction(con):
            con.run("SELECT pg_advisory_xact_lock(:id)", id=lock_id)
            plan = compute(read_inputs(con))
            written = write(con, plan)
    except Exception as e:  # noqa: BLE001 - 적재 결과는 이미 커밋됐다. 실패는 ERROR(알람)와 failed 행으로 남긴다
        error = f"{type(e).__name__}: {e}"[:MAX_ERROR_LENGTH]
        log.error("predicted_lineups failed (%s): %s", trigger, error)
        try:
            runs.finish(con, run_id, "failed", 0, error, {"trigger": trigger})
        except Exception as finish_error:  # noqa: BLE001 - 기록 실패가 원래 오류를 가리지 않게
            log.warning("Could not record predicted lineups run %s as failed: %s: %s", run_id,
                        type(finish_error).__name__, finish_error)
        return {"status": "failed", "trigger": trigger, "runId": run_id, "error": error}
    summary = {"trigger": trigger, "method": rule.METHOD, **written, **plan.details}
    runs.finish(con, run_id, "success", written["lineups"]["written"] + written["hitCount"]["updated"], None, summary)
    log.info("predicted_lineups %s", json.dumps(summary, ensure_ascii=False), extra={"predictedLineups": summary})
    return {"status": "success", "runId": run_id, **summary}
