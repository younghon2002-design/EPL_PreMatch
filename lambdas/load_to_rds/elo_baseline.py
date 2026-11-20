"""Elo 기준선 elo-baseline-v1을 DB에 쓴다: predictions(킥오프 전 경기)·prediction_history, team_elo,
collection_runs(source elo-baseline).

load_to_rds가 적재를 커밋한 뒤 같은 실행에서 부른다(handler.after_load). 계산은 load_to_rds/elo.py(순수 파이썬).

입력 (read_inputs)
    이번 시즌 = max(matches.season). 그 시즌은 matches(football-data.org가 하루 이틀 빠름), 계수 파일의 firstSeason(2011)부터
    그 전 시즌은 fduk_results(V8). 두 출처는 teams.fduk_name으로 잇는다. 끝난 경기는 FINISHED이고 점수가 둘 다 있는 것만.
    날짜는 영국 날짜(kickoff_at AT TIME ZONE 'Europe/London'): 과거 표의 CSV 날짜와 같은 기준이고 정렬에 쓴다.
    멈추는 경우(EloError): 이번 시즌 팀의 fduk_name이 비었음, 과거 시즌 하나라도 380경기가 아님(적재 전 빈 표 포함),
    시즌 경계마다 새 팀이 3팀이 아님(출처 사이 표기 불일치)

쓰기 (한 트랜잭션, 적재와 같은 advisory 잠금)
    predictions  이번 시즌 SCHEDULED·TIMED 경기 중 쓰는 순간 kickoff_at > clock_timestamp()인 것만 넣거나 덮는다.
                 킥오프가 지났거나 연기·중단·취소된 경기는 쓰지도 덮지도 않는다(연기 전에 쓴 행은 그대로).
                 값(확률·features)이 같으면 덮지 않는다: predicted_at = 그 값을 낸 계산의 시각(트랜잭션 시작 now(),
                 킥오프 전이 보장된다). features = {eloHome, eloAway, eloDiff} (eloDiff = 모델 입력 (홈 − 원정)/100,
                 키 이름은 팀원 모델과 같은 규칙: 끝에 Home/Away. V9가 예전 homeElo·awayElo 행의 키를 바꿨다)
    prediction_history  위에서 넣거나 바꾼 행을 같은 문장(CTE)에서 같은 값·predicted_at으로 남긴다(V9).
                 그래서 predictions의 모든 행에 이력 행이 있고, Elo 이력은 값이 바뀐 시점만이다
    team_elo     teams에 있는 팀의 2011년부터 경기일마다 '그 날짜 경기를 반영한 뒤' Elo (영국 날짜, V8 주석). 값이 같으면 그대로

언제 계산하나 (decide). mode elo(수동)는 항상. 그 밖에는:
    1. 실패 반복 억제: 마지막 elo-baseline 실행이 failed(또는 STALE_RUNNING_MINUTES 넘은 running)이고 BACKOFF_MINUTES 안에
       시작했고 그 뒤 끝난 결과 적재가 없으면 건너뛴다(ERROR·행 없음). STALE 안의 running이면 다른 실행이 계산 중이라 건너뛴다
    2. 결과 적재(football-data-matches, football-data-uk-history의 끝까지 돈 적재, 넣은 행 > 0)가 마지막 성공한 계산보다 늦게 끝남
    3. 기준선 행이 없는 이번 시즌 예정 경기(SCHEDULED·TIMED, 킥오프 전)가 있음
상태를 collection_runs에서 읽으므로 실패하거나 시간이 모자라 건너뛴 계산은 다음 실행이 이어 받는다.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from common import db, runs
from load_to_rds import elo

log = logging.getLogger(__name__)

SOURCE = "elo-baseline"                     # collection_runs.source
RESULT_SOURCES = ("football-data-matches", "football-data-uk-history")
OPEN_STATUSES = ("SCHEDULED", "TIMED")      # backend VoteService.OPEN_STATUSES와 같다
FINISHED = "FINISHED"
MATCHES_PER_SEASON = 380
BACKOFF_MINUTES = 60
STALE_RUNNING_MINUTES = 15                  # pending.STALE_RUNNING_MINUTES와 같다
MIN_SECONDS = 60                            # Lambda 남은 시간이 이보다 적으면 시작하지 않는다(다음 실행이 이어 받음)
ELO_PLACES = Decimal("0.01")                # team_elo.elo numeric(7,2)
MAX_ERROR_LENGTH = 300


@dataclass
class Inputs:
    games: list
    current_season: int
    open_ids: list                          # 이번 시즌 SCHEDULED·TIMED 경기 (쓰기 직전 SQL이 킥오프를 다시 본다)
    team_ids: dict                          # fduk_name → team_id (teams)
    history_seasons: list = field(default_factory=list)


def read_inputs(con, first_season):
    current = con.run("SELECT max(season) FROM matches")[0][0]
    if current is None:
        raise elo.EloError("matches is empty: load football-data-matches first")
    current = int(current)
    rows = con.run(
        "SELECT m.match_id, (m.kickoff_at AT TIME ZONE 'Europe/London')::date, m.home_team_id, m.away_team_id, "
        "th.fduk_name, ta.fduk_name, m.status, m.home_score, m.away_score "
        "FROM matches m JOIN teams th ON th.team_id = m.home_team_id JOIN teams ta ON ta.team_id = m.away_team_id "
        "WHERE m.season = :season ORDER BY m.match_id", season=current)
    unnamed = sorted({tid for r in rows for tid, name in ((r[2], r[4]), (r[3], r[5])) if name is None})
    if unnamed:
        raise elo.EloError(f"season {current}: teams.fduk_name is empty for team_id {unnamed} "
                           f"(needed to join the past results)")
    games, open_ids = [], []
    for match_id, day, _, _, home, away, status, hs, as_ in rows:
        played = status == FINISHED and hs is not None and as_ is not None
        games.append(elo.Game(match_id, current, day, home, away, hs if played else None, as_ if played else None))
        if status in OPEN_STATUSES:
            open_ids.append(match_id)
    history = con.run("SELECT season, match_date, home_name, away_name, home_score, away_score FROM fduk_results "
                      "WHERE season >= :first AND season < :current ORDER BY season, match_date, home_name",
                      first=first_season, current=current)
    counts = {}
    for season, day, home, away, hs, as_ in history:
        counts[season] = counts.get(season, 0) + 1
        games.append(elo.Game(("fduk", season, home, away), season, day, home, away, hs, as_))
    expected = list(range(first_season, current))
    bad = [s for s in expected if counts.get(s) != MATCHES_PER_SEASON]
    if bad:
        raise elo.EloError(f"fduk_results: season(s) {bad} do not have {MATCHES_PER_SEASON} matches "
                           f"(load football-data-uk-history first)")
    team_ids = {name: tid for tid, name in con.run("SELECT team_id, fduk_name FROM teams WHERE fduk_name IS NOT NULL")}
    return Inputs(games, current, sorted(open_ids), team_ids, expected)


@dataclass
class Plan:
    predictions: list                       # (match_id, p_home, p_draw, p_away, features json)
    team_elo: list                          # (team_id, rating_date, elo)
    season_start: dict                      # 이번 시즌 {팀: 시즌 시작 Elo}


def features_json(home_elo, away_elo, diff):
    return json.dumps({"eloHome": home_elo, "eloAway": away_elo, "eloDiff": diff}, sort_keys=True)


def compute(inputs, coef):
    elo.check_promotions(inputs.games)
    result = elo.run_elo(inputs.games, coef.k, coef.hfa, coef.start)
    predictions = []
    for match_id in inputs.open_ids:
        home_elo, away_elo = result.pre[match_id]
        x = result.diff[match_id]
        predictions.append((match_id, *elo.rounded(coef.probs(x)), features_json(home_elo, away_elo, x)))
    ratings = {}
    for g in inputs.games:
        if g.game_id not in result.post:
            continue
        for name, value in zip((g.home, g.away), result.post[g.game_id]):
            team_id = inputs.team_ids.get(name)
            if team_id is not None:
                ratings[(team_id, g.date)] = Decimal(value).quantize(ELO_PLACES, ROUND_HALF_UP)
    team_elo = [(tid, day, value) for (tid, day), value in sorted(ratings.items())]
    return Plan(predictions, team_elo, result.season_start.get(inputs.current_season, {}))


# 넣거나 바꾼 predictions 행을 같은 문장에서 prediction_history에도 남긴다(V9, 값이 바뀐 계산만 = 바뀐 시점).
# 바깥 INSERT에 ON CONFLICT가 없다: predicted_at이 이 트랜잭션의 now()라 겹칠 수 없고, 겹치면 크게 실패해야 한다
UPSERT_PREDICTIONS = """
WITH up AS (
    INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at, features)
    SELECT v.match_id, :version, v.p_home, v.p_draw, v.p_away, now(), CAST(v.features AS jsonb)
    FROM unnest(CAST(:ids AS integer[]), CAST(:p_home AS numeric[]), CAST(:p_draw AS numeric[]),
                CAST(:p_away AS numeric[]), CAST(:features AS text[])) AS v (match_id, p_home, p_draw, p_away, features)
    JOIN matches m ON m.match_id = v.match_id
    WHERE m.kickoff_at > clock_timestamp() AND m.status IN ('SCHEDULED', 'TIMED')
    ON CONFLICT (match_id, model_version) DO UPDATE SET
        p_home = EXCLUDED.p_home, p_draw = EXCLUDED.p_draw, p_away = EXCLUDED.p_away,
        predicted_at = EXCLUDED.predicted_at, features = EXCLUDED.features
    WHERE (predictions.p_home, predictions.p_draw, predictions.p_away, predictions.features)
          IS DISTINCT FROM (EXCLUDED.p_home, EXCLUDED.p_draw, EXCLUDED.p_away, EXCLUDED.features)
    RETURNING match_id, model_version, predicted_at, p_home, p_draw, p_away, features
)
INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away, features)
SELECT match_id, model_version, predicted_at, p_home, p_draw, p_away, features FROM up
RETURNING match_id
"""

COUNT_WRITABLE = """
SELECT count(*) FROM matches
WHERE match_id = ANY(CAST(:ids AS integer[])) AND kickoff_at > clock_timestamp() AND status IN ('SCHEDULED', 'TIMED')
"""

UPSERT_TEAM_ELO = """
INSERT INTO team_elo (team_id, rating_date, elo)
SELECT * FROM unnest(CAST(:team_ids AS integer[]), CAST(:dates AS date[]), CAST(:elos AS numeric[]))
ON CONFLICT (team_id, rating_date) DO UPDATE SET elo = EXCLUDED.elo
WHERE team_elo.elo IS DISTINCT FROM EXCLUDED.elo
RETURNING team_id
"""


def write(con, plan):
    ids = [p[0] for p in plan.predictions]
    writable = con.run(COUNT_WRITABLE, ids=ids)[0][0] if ids else 0
    written = 0
    if ids:
        written = len(con.run(UPSERT_PREDICTIONS, version=elo.MODEL_VERSION, ids=ids,
                              p_home=[p[1] for p in plan.predictions], p_draw=[p[2] for p in plan.predictions],
                              p_away=[p[3] for p in plan.predictions], features=[p[4] for p in plan.predictions]))
    team_written = 0
    if plan.team_elo:
        team_written = len(con.run(UPSERT_TEAM_ELO, team_ids=[t[0] for t in plan.team_elo],
                                   dates=[t[1] for t in plan.team_elo], elos=[t[2] for t in plan.team_elo]))
    return {"predictions": {"written": written, "unchanged": writable - written, "notWritten": len(ids) - writable},
            "teamElo": {"rows": len(plan.team_elo), "written": team_written}}


# 언제 계산하나

@dataclass(frozen=True)
class LastRun:
    status: str
    started_at: datetime
    stale: bool                             # running인데 STALE_RUNNING_MINUTES보다 오래됨
    recent: bool                            # BACKOFF_MINUTES 안에 시작


@dataclass(frozen=True)
class State:
    last_results: datetime | None           # 결과 적재가 끝난 가장 늦은 시각
    last_success: datetime | None           # 마지막 성공한 계산의 시작 시각
    last_run: LastRun | None
    missing: bool                           # 기준선 행이 없는 이번 시즌 예정 경기가 있음


def read_state(con):
    patterns = [f"raw/{s}/%" for s in RESULT_SOURCES]
    last_results = con.run(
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
    missing = con.run(
        "SELECT EXISTS (SELECT 1 FROM matches m WHERE m.season = (SELECT max(season) FROM matches) "
        "AND m.status IN ('SCHEDULED', 'TIMED') AND m.kickoff_at > now() AND NOT EXISTS "
        "(SELECT 1 FROM predictions p WHERE p.match_id = m.match_id AND p.model_version = :version))",
        version=elo.MODEL_VERSION)[0][0]
    return State(last_results, last_success, last_run, bool(missing))


def decide(state):
    """(trigger, None) 계산한다 / (None, 건너뛰는 이유). 이유가 None이면 할 일이 없는 것."""
    last = state.last_run
    newer_results = state.last_results is not None
    if last is not None:
        if last.status == "running" and not last.stale:
            return None, "inProgress"
        failed = last.status == "failed" or (last.status == "running" and last.stale)
        if failed and last.recent and not (newer_results and state.last_results > last.started_at):
            return None, "recentFailure"
    if newer_results and (state.last_success is None or state.last_results > state.last_success):
        return "newResults", None
    if state.missing:
        return "missingPredictions", None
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
        log.warning("elo_baseline not started: %.0fs left (needs %ds); the next run picks it up", left, MIN_SECONDS)
        return {"status": "skipped", "reason": "timeLeft"}
    trigger, reason = decide(read_state(con))
    if trigger is None:
        return None if reason is None else {"status": "skipped", "reason": reason}
    return run(con, trigger, lock_id)


def run(con, trigger, lock_id):
    run_id = runs.start(con, SOURCE, {"trigger": trigger})
    try:
        coef = elo.load_coefficients(elo.COEFFICIENTS_FILE)
        with db.transaction(con):
            con.run("SELECT pg_advisory_xact_lock(:id)", id=lock_id)
            inputs = read_inputs(con, coef.first_season)
            plan = compute(inputs, coef)
            written = write(con, plan)
    except Exception as e:  # noqa: BLE001 - 적재 결과는 이미 커밋됐다. 실패는 ERROR(알람)와 failed 행으로 남긴다
        error = f"{type(e).__name__}: {e}"[:MAX_ERROR_LENGTH]
        log.error("elo_baseline failed (%s): %s", trigger, error)
        try:
            runs.finish(con, run_id, "failed", 0, error, {"trigger": trigger})
        except Exception as finish_error:  # noqa: BLE001 - 기록 실패가 원래 오류를 가리지 않게
            log.warning("Could not record elo run %s as failed: %s: %s", run_id, type(finish_error).__name__,
                        finish_error)
        return {"status": "failed", "trigger": trigger, "runId": run_id, "error": error}
    summary = {"trigger": trigger, **written,
               "inputs": {"currentSeason": inputs.current_season, "historySeasons": len(inputs.history_seasons),
                          "games": len(inputs.games), "finished": sum(1 for g in inputs.games if g.played),
                          "open": len(inputs.open_ids)},
               "coefficients": elo.COEFFICIENTS_FILE.name}
    runs.finish(con, run_id, "success", written["predictions"]["written"], None, summary)
    log.info("elo_baseline %s", json.dumps(summary, ensure_ascii=False), extra={"eloBaseline": summary})
    return {"status": "success", "runId": run_id, **summary}
