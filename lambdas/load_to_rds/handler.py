"""load-to-rds: 수집 원본을 읽어 RDS에 upsert한다 (VPC 안).

source별 적재 대상 (적재 순서는 lambdas/README.md):
    football-data-matches → matches, football-data-standings → standings          (collect-football-data)
    fpl-bootstrap → players, fpl-fixtures → matches.fpl_fixture_id                 (collect-fpl)
    fpl-history → player_match_stats                                               (collect-fpl-history)
    fpl-best-xi → best_xi_rounds·best_xi_players (한 번 넣고 고정)                   (collect-fpl-history)
    football-data-uk-e0 → matches.home_xg·away_xg·xg_source                        (collect-football-data-uk)
    football-data-uk-history → fduk_results (과거 15시즌 결과, Elo 기준선 입력)      (collect-football-data-uk history)
    api-football-fixtures → matches.apifootball_fixture_id, match_stats, lineups(actual),
                            players.apifootball_id, match_player_ratings          (collect-match-stats)
    api-football-lineups → matches.apifootball_fixture_id, lineups(official), players.apifootball_id  (collect-lineups)
    football-data-teams → players.footballdata_id·fd_birth_date·nationality              (collect-player-info fd-squads)
    api-football-squads → players.apifootball_id·apifootball_match·shirt_number         (collect-player-info af-squads)
    wiki-transfers → transfers (위키백과 이적·임대 표, 우리 20팀이 낀 행)                 (collect-player-info wiki-transfers)
    wikidata-careers → players.wikidata_*, player_careers (위키데이터 소속 이력)          (collect-player-info wikidata)
    model-predictions → prediction_history, predictions(팀원 모델)                        (model-batch, 9-a 업로드 도구)
    model-ratings·model-simulation·model-performance → model_results                     (model-batch, 9-a 업로드 도구)

event (일곱 중 하나):
    {"mode": "pending", "days": 2, "entryPoint": "schedule"}     최근 days일의 밀린 원본 모두 (load_to_rds/pending.py,
                                                                "sources": [...]를 주면 그 원본 종류만)
    {"mode": "elo"}                                             적재 없이 Elo 기준선만 다시 계산 (수동, 언제나 계산)
    {"mode": "lineups"}                                         적재 없이 예상 선발(rule-v2)만 다시 계산 (수동, 언제나 계산)
    {"mode": "ratings", "after": "<키>"}                        저장된 api-football-fixtures 원본으로 선수 평점만 쓴다
                                                                (V17 백필, load_to_rds/ratings_backfill.py, after는 선택)
    {"source": "football-data-matches"}                         그 source의 가장 최근 원본
    {"source": "football-data-matches", "key": "raw/.../1425.json"}  지정한 원본
    S3 업로드 이벤트 {"Records": [{"s3": {"object": {"key": ...}}}]}   키에서 source를 읽는다(8단계용)

collection_runs는 이 함수가 쓴다(수집 함수는 VPC 밖이라 DB에 닿지 않음). source는 데이터를 만든 수집 함수 이름이다.
연결하면 먼저 flyway_schema_history로 V9 이상인지 확인하고, 아니면 아무것도 쓰지 않고 LoadError로 끝난다.
파싱이 끝난 뒤에만 한 트랜잭션으로 upsert하고, 실패하면 롤백한 뒤 run을 failed로 남긴다.
적재가 끝나면 상태를 정한다 (run_status):
    failed   원본 묶음의 run.status가 failed(수집 실패)이고 넣은 것이 없음
    partial  수집 실패인데 일부 넣음 / run.status가 partial(수집 함수가 일부만 못 했다고 남김: 늦은 재수집 실패,
             뉴스 피드 일부 실패·요약 못 함) / 예상 밖 이유로 건너뛴 행이 있음 / 데이터가 빠진 warnings가 있음
    success  그 밖 (notFinished처럼 예상된 건너뛰기, unmappedStarters 같은 매핑 품질 경고(MAPPING_WARNINGS)만 있으면 success)
결과에도 같은 status를 넣는다(run_local.py는 failed면 종료 코드 1).

적재 뒤 계산 (AFTER_LOAD_STEPS, 순서대로): 적재가 커밋된 뒤 같은 연결로 필요할 때만 계산해 결과에 붙인다.
    Elo 기준선 (load_to_rds/elo_baseline.py)          → "elo",     collection_runs source elo-baseline
    예상 선발 rule-v2 (load_to_rds/predicted_lineups.py) → "lineups", collection_runs source predicted-lineups
하나가 실패해도 다른 단계와 적재 결과·status는 그대로이고, 실패는 ERROR 로그(epl-failed-runs)와 그 source의
collection_runs에 남는다. mode elo·lineups만 그 단계 결과의 status(success·failed)가 결과 status다.
"""

import logging
from dataclasses import dataclass
from typing import Callable
from urllib.parse import unquote_plus

import pg8000.native

from common import api_football as af
from common import db, runs, storage
from load_to_rds import (api_football, best_xi, elo_baseline, football_data, football_data_uk,
                         football_data_uk_history, fpl, model_predictions, model_results, news, pending, player_info,
                         predicted_lineups, ratings_backfill, wiki_transfers, wikidata_careers)

log = logging.getLogger(__name__)

# 이 코드가 쓰는 스키마: V7(collection_runs.status partial·details, lineups.fetched_at), V8(fduk_results),
# V9(Elo features 키 eloHome·eloAway, prediction_history, model_results). V10(news_articles.thumbnail_url)은 뉴스 적재만
# 쓴다: 확인 버전을 10으로 올리면 V10보다 먼저 배포됐을 때 모든 적재가 멈추므로 9로 둔다. V10 전 DB에서는 뉴스 적재만
# 'column thumbnail_url does not exist'로 실패하고(ERROR, collection_runs), V10 뒤 key 지정 적재로 다시 넣는다(runbook 1-d).
# 배포는 웹(deploy-asg.ps1, V10 적용) 다음 Lambda(deploy-app.ps1)
# 연결하자마자 확인한다. AWS는 예약 적재를 끈 채 V9를 RDS에 적용(백엔드 Flyway)하고 곧바로 이 코드를 배포한다
# (infra/runbook.md 1-b: V9 DB에서 옛 코드가 Elo를 돌리면 열린 경기를 옛 키로 다시 쓴다)
REQUIRED_SCHEMA_VERSION = 9
APPLY_MIGRATIONS = "local: docker compose run --rm flyway, or start the backend"
UNDEFINED_TABLE = "42P01"  # PostgreSQL SQLSTATE: 테이블이 없다

# 모든 적재가 트랜잭션 처음에 잡는 advisory 잠금 키('EPLL'). 한 번에 하나만 쓴다: Lambda 예약 동시성 1은 Lambda끼리만
# 막으므로 run_local·psql 같은 Lambda 밖 적재와 겹쳐도 DB가 줄 세운다. 트랜잭션 잠금이라 커밋·롤백·세션 종료
# (클라이언트가 죽으면 idle_in_transaction 30초)로 풀린다. 기다림은 statement_timeout(기본 60초)까지다
LOAD_LOCK_ID = 0x45504C4C

# 정상 동작에서 늘 생기는 건너뛰기 (partial로 만들지 않는다)
EXPECTED_SKIPS = frozenset({"notFinished", "notEpl", "alreadyStarted", "notScheduled", "incompleteLineup", "noXg",
                            "olderThanStored"})


# 매핑 품질 경고: 데이터는 넣었고 선수 이름이 맞지 않았거나(적재 순서 포함) 짝이 충돌했을 뿐이다.
# 결과·details에는 남기지만 status를 partial로 만들지 않는다 (철자가 다른 선수 한 명이 그 팀의 모든 적재를 partial로 만들지 않게)
# 12-1 선수 정보: 팀 명단 선수를 못 찾음(unmatchedPlayers), 조건이 모자라 저장하지 않은 weak 짝(weakRejected),
# FPL과 생년월일이 다른 짝(birthDateConflicts, 보일 값은 backend가 고른다)도 같다
MAPPING_WARNINGS = frozenset({"unmappedStarters", "linkConflicts", "noFplStarters", "noSquad", "unmatchedPlayers",
                              "weakRejected", "birthDateConflicts"})
# 적재 결과 details 중 collection_runs.details에도 남기는 것 (선수 정보 매칭의 단계별 수·실패 목록, 각 목록 최대 200)
# V17: 베스트 11의 새로 넣은 라운드·건너뛴 라운드와 이유, 선수 평점의 수(ratingCheck)·쓰기 오류(ratingsError)
RUN_DETAIL_KEYS = ("matchStages", "unmatched", "birthDateConflicts", "windows", "careers", "koLabelDiffers",
                   "bestXiRounds", "ratingCheck", "ratingsError")


@dataclass(frozen=True)
class Loader:
    collector: str
    parse: Callable
    upsert: Callable
    read: Callable = storage.load_raw
    expected_skips: frozenset = EXPECTED_SKIPS


# football-data 원본에는 지난 시즌 강등팀처럼 teams에 없는 팀이 늘 있다
FOOTBALL_DATA_SKIPS = EXPECTED_SKIPS | {"unknownTeam"}

LOADERS = {
    "football-data-matches": Loader("collect-football-data", football_data.parse_matches,
                                    football_data.upsert_matches, expected_skips=FOOTBALL_DATA_SKIPS),
    "football-data-standings": Loader("collect-football-data", football_data.parse_standings,
                                      football_data.upsert_standings, expected_skips=FOOTBALL_DATA_SKIPS),
    "fpl-bootstrap": Loader("collect-fpl", fpl.parse_bootstrap, fpl.upsert_players),
    "fpl-fixtures": Loader("collect-fpl", fpl.parse_fixtures, fpl.upsert_fixture_ids),
    "fpl-history": Loader("collect-fpl-history", fpl.parse_history, fpl.upsert_player_stats, fpl.read_history),
    # 누적 원본이라 저장된 라운드가 늘 다시 온다: 이미 있는 라운드는 바꾸지 않고 alreadyStored로 센다
    best_xi.SOURCE: Loader(best_xi.COLLECTOR, best_xi.parse, best_xi.upsert, best_xi.read,
                           expected_skips=EXPECTED_SKIPS | {"alreadyStored"}),
    "football-data-uk-e0": Loader("collect-football-data-uk", football_data_uk.parse_csv, football_data_uk.upsert_xg,
                                  football_data_uk.read_csv),
    # 오래된 CSV 끝의 쉼표만 있는 줄은 늘 있다
    "football-data-uk-history": Loader("collect-football-data-uk", football_data_uk_history.parse_history,
                                       football_data_uk_history.upsert_history,
                                       expected_skips=EXPECTED_SKIPS | {"blankLine"}),
    "api-football-fixtures": Loader("collect-match-stats", api_football.parse_bundle, api_football.upsert_bundle,
                                    api_football.read_bundle),
    "api-football-lineups": Loader("collect-lineups", api_football.parse_official, api_football.upsert_official,
                                   api_football.read_bundle),
    # 뉴스 (load_to_rds/news.py): 지우지 않고 계속 보관한다 (11-26, epl_loader에 DELETE 없음)
    news.SOURCE: Loader(news.COLLECTOR, news.parse, news.upsert),
    # 킥오프 뒤에 계산한 줄은 규칙대로 쓰지 않는다 (load_to_rds/model_predictions.py)
    "model-predictions": Loader(model_predictions.COLLECTOR, model_predictions.parse, model_predictions.upsert,
                                model_predictions.read_csv, expected_skips=EXPECTED_SKIPS | {"afterKickoff"}),
    # 12-1 선수 정보 (load_to_rds/player_info.py)
    player_info.FD_SOURCE: Loader(player_info.COLLECTOR, player_info.parse_fd_teams, player_info.upsert_fd_teams),
    player_info.AF_SOURCE: Loader(player_info.COLLECTOR, player_info.parse_af_squads, player_info.upsert_af_squads),
    # 위키 이적 표에는 우리 팀이 안 낀 행(하부 리그끼리)이 늘 있다
    wiki_transfers.SOURCE: Loader(wiki_transfers.COLLECTOR, wiki_transfers.parse, wiki_transfers.upsert,
                                  expected_skips=EXPECTED_SKIPS | {"notOurTeams"}),
    wikidata_careers.SOURCE: Loader(wikidata_careers.COLLECTOR, wikidata_careers.parse, wikidata_careers.upsert),
    # 팀원 모델 결과 JSON (load_to_rds/model_results.py)
    **{source: Loader(model_results.COLLECTOR, model_results.parse, model_results.upsert, model_results.read_json)
       for source in model_results.SOURCES},
}


class LoadError(Exception):
    pass


# collection_runs.error에서 수집 실패 이유 부분의 상한 (전체는 runs.MAX_ERROR_LENGTH)
MAX_COLLECTOR_REASON_LENGTH = 500
# 수집 함수가 run.problem에 남긴 한 줄(partial·failed의 이유, 이름·건수만)의 상한
MAX_PROBLEM_LENGTH = 300
MAX_STOPPED_BY_LENGTH = 120


def _reason_counts(entries, wanted=None):
    """[{reason, ...}] → {이유: 건수}. wanted를 주면 그 이유만."""
    counts = {}
    for entry in entries or []:
        reason = entry.get("reason") if isinstance(entry, dict) else None
        if isinstance(reason, str) and (wanted is None or reason in wanted):
            counts[reason] = counts.get(reason, 0) + 1
    return counts


def _backfill_summary(backfill):
    """묶음의 7일 백필 기록(collect-match-stats) 요약: 실패 이유(problems)와 실행을 failed로 만든 못 받은 이유(missing)."""
    if not isinstance(backfill, dict):
        return None
    return {"problems": _reason_counts(backfill.get("problems")),
            "missing": _reason_counts(backfill.get("missing"), af.BACKFILL_FAILING_MISSING)}


def _collector_summary(run, backfill=None):
    """원본 묶음의 run(common/api_football.py 맨 위)과 백필 기록 요약. run이 없거나 모양이 다르면 None."""
    if not isinstance(run, dict):
        return None
    summary = {"status": run.get("status"), "calls": run.get("calls"), "failed": len(run.get("failed") or []),
               "failedDates": len(run.get("failedDates") or []), "stoppedBy": run.get("stoppedBy"),
               "skipped": {k: len(v) for k, v in (run.get("skipped") or {}).items() if isinstance(v, list)}}
    if isinstance(run.get("problem"), str) and run["problem"]:
        summary["problem"] = run["problem"][:MAX_PROBLEM_LENGTH]
    backfill_summary = _backfill_summary(backfill)
    if backfill_summary is not None:
        summary["backfill"] = backfill_summary
    return summary


def collector_failure(collector):
    """수집 실행을 failed로 만든 이유 한 줄: 실패한 호출, 멈춘 오류, 시간 부족, 백필 문제·포기 이유.
    이유 이름과 건수, API 오류 문장(stoppedBy, 키는 없음)만 넣고 길이를 자른다. 모든 skipped 건수는 details에만 둔다."""
    parts = []
    if collector["failed"]:
        parts.append(f"failed calls {collector['failed']}")
    if collector["failedDates"]:
        parts.append(f"failed dates {collector['failedDates']}")
    if collector["stoppedBy"]:
        parts.append(f"stopped by {str(collector['stoppedBy'])[:MAX_STOPPED_BY_LENGTH]}")
    over_time = {k: v for k, v in collector["skipped"].items() if v and af.is_over_time(k)}
    if over_time:
        parts.append(f"over time {over_time}")
    backfill = collector.get("backfill") or {}
    if backfill.get("problems"):
        parts.append(f"backfill problems {backfill['problems']}")
    if backfill.get("missing"):
        parts.append(f"backfill missing {backfill['missing']}")
    if collector.get("problem"):
        parts.append(collector["problem"])
    text = "collector run failed: " + (", ".join(parts) if parts else "no reason recorded")
    return text[:MAX_COLLECTOR_REASON_LENGTH]


def collector_partial(collector):
    """수집 함수가 run.status partial로 남긴 실행의 이유 한 줄: 수집 함수가 쓴 run.problem, 없으면 실패한 호출 수."""
    reason = collector.get("problem") or (f"failed calls {collector['failed']}" if collector["failed"]
                                          else "no reason recorded")
    return ("collector run partial: " + reason)[:MAX_COLLECTOR_REASON_LENGTH]


def run_status(result, collector_run, expected_skips, collector_backfill=None):
    """(status, error 요약 또는 None). 모양은 이 모듈 맨 위."""
    collector = _collector_summary(collector_run, collector_backfill)
    collector_failed = collector is not None and collector["status"] == "failed"
    collector_partial_run = collector is not None and collector["status"] == "partial"
    unexpected = {k: v for k, v in result.skipped_by.items() if v and k not in expected_skips}
    missing = {k: v for k, v in result.warnings.items() if v and k not in MAPPING_WARNINGS}
    problems = []
    if collector_failed:
        problems.append(collector_failure(collector))
    elif collector_partial_run:
        problems.append(collector_partial(collector))
    if unexpected:
        problems.append(f"skippedBy {unexpected}")
    if missing:
        problems.append(f"warnings {missing}")
    if collector_failed and result.upserted == 0:
        return "failed", "; ".join(problems)
    if problems:
        return "partial", "; ".join(problems)
    return "success", None


def resolve(event, store):
    """(source, key). 잘못된 이벤트는 DB에 연결하기 전에 거른다."""
    event = event or {}
    records = event.get("Records")
    if records:
        key = unquote_plus(records[0]["s3"]["object"]["key"])
        source = storage.source_of(key)
    else:
        source = event.get("source")
        if source not in LOADERS:
            raise LoadError(f"Unknown source: {source!r} (known: {', '.join(sorted(LOADERS))})")
        key = event.get("key") or storage.latest_raw_key(store, source)
        if key is None:
            raise LoadError(f"No raw file for source {source}")
    if source not in LOADERS:
        raise LoadError(f"Unknown source: {source!r}")
    if storage.source_of(key) != source:
        raise LoadError(f"Key {key} does not belong to source {source}")
    return source, key


def check_schema(con):
    """DB에 적용된 Flyway 버전이 REQUIRED_SCHEMA_VERSION 이상인지 본다. 아니면 아무것도 쓰기 전에 LoadError."""
    try:
        versions = con.run("SELECT version FROM flyway_schema_history WHERE success AND version IS NOT NULL")
    except pg8000.native.DatabaseError as e:
        detail = e.args[0] if e.args and isinstance(e.args[0], dict) else {}
        if detail.get("C") == UNDEFINED_TABLE:
            raise LoadError(f"flyway_schema_history not found: apply the migrations first ({APPLY_MIGRATIONS})") from e
        # 권한(42501)·시간 초과(57014) 등은 마이그레이션 문제가 아니다: SQLSTATE와 서버 메시지를 그대로 알린다
        raise LoadError(f"Could not read flyway_schema_history (SQLSTATE {detail.get('C')}): "
                        f"{detail.get('M', e)}") from e
    applied = max((int(str(v).split(".")[0]) for (v,) in versions), default=0)
    if applied < REQUIRED_SCHEMA_VERSION:
        raise LoadError(f"DB schema is V{applied}, load-to-rds needs V{REQUIRED_SCHEMA_VERSION} or later. "
                        f"Apply the migrations first ({APPLY_MIGRATIONS}); nothing was written")


def load_key(con, store, source, key):
    """원본 하나를 적재하고 collection_runs에 남긴다(스키마 확인이 끝난 연결). 결과 dict, 실패하면 원래 예외."""
    loader = LOADERS[source]
    run_id = runs.start(con, loader.collector, {"key": key})
    try:
        rows = loader.parse(loader.read(store, key))
        with db.transaction(con):
            con.run("SELECT pg_advisory_xact_lock(:id)", id=LOAD_LOCK_ID)
            result = loader.upsert(con, rows)
    except Exception as e:
        # 원래 오류를 먼저 남긴다: 연결이 끊겼으면 아래 실패 기록도 실패해 원인이 묻히기 쉽다
        log.error("Load failed for %s %s: %s: %s", source, key, type(e).__name__, e)
        try:
            runs.finish(con, run_id, "failed", 0, f"{source} {key}: {type(e).__name__}: {e}", {"key": key})
        except Exception as finish_error:  # noqa: BLE001 - 기록 실패가 원래 오류를 가리지 않게
            log.warning("Could not record run %s as failed (it stays running): %s: %s", run_id,
                        type(finish_error).__name__, finish_error)
        raise
    collector_run = getattr(rows, "collector_run", None)
    collector_backfill = getattr(rows, "collector_backfill", None)
    status, error = run_status(result, collector_run, loader.expected_skips, collector_backfill)
    runs.finish(con, run_id, status, result.upserted, error,
                {"key": key, "skippedBy": result.skipped_by, "warnings": result.warnings,
                 "collectorRun": _collector_summary(collector_run, collector_backfill),
                 **{k: result.details[k] for k in RUN_DETAIL_KEYS if k in result.details}})
    if status != "success":
        log.warning("Load of %s finished %s: %s", key, status, error)
    return {"source": source, "key": key, "collector": loader.collector, "runId": run_id, "status": status,
            **result.summary()}


@dataclass(frozen=True)
class AfterLoadStep:
    """적재가 커밋된 뒤 같은 연결로 도는 계산 하나. module은 maybe_run(con, *, lock_id, context)과 MAX_ERROR_LENGTH를 가진다
    (호출할 때 속성을 찾으므로 테스트가 maybe_run을 바꿔 끼울 수 있다)."""
    key: str        # 결과 dict에 붙는 이름
    name: str       # 로그 이름
    module: object


# 순서대로 돈다. 각 단계의 실패는 다음 단계와 적재 결과를 바꾸지 않는다
AFTER_LOAD_STEPS = (
    AfterLoadStep("elo", "elo_baseline", elo_baseline),
    AfterLoadStep("lineups", "predicted_lineups", predicted_lineups),
)


def after_load(con, context, result):
    """적재가 끝난 뒤 AFTER_LOAD_STEPS. 어떤 예외도 적재 결과를 바꾸지 않고 ERROR로만 남긴다."""
    for step in AFTER_LOAD_STEPS:
        try:
            step_result = step.module.maybe_run(con, lock_id=LOAD_LOCK_ID, context=context)
        except Exception as e:  # noqa: BLE001 - 상태 확인 단계의 실패(연결 끊김 등)도 적재 결과를 가리지 않게
            error = f"{type(e).__name__}: {e}"[:step.module.MAX_ERROR_LENGTH]
            log.error("%s failed before it started: %s", step.name, error)
            step_result = {"status": "failed", "error": error}
        if step_result is not None:
            result[step.key] = step_result
    return result


def handle_pending(event, context, store, connect, now=None):
    try:
        days, entry_point, sources = pending.parse_event(event)
    except pending.PendingEventError as e:
        raise LoadError(str(e)) from None
    con = connect()
    try:
        check_schema(con)
        result = pending.run(con, store, lambda source, key: load_key(con, store, source, key), days, entry_point,
                             context, now, sources)
        return after_load(con, context, result)
    finally:
        db.close_quietly(con)


def handle_manual_step(event, connect, mode, module):
    """적재 없이 적재 뒤 계산 하나만 (mode elo·lineups). 언제나 계산한다."""
    unknown = sorted(set(event) - {"mode"})
    if unknown:
        raise LoadError(f"Unknown {mode} event field: {', '.join(unknown)} (known: mode)")
    con = connect()
    try:
        check_schema(con)
        return {"mode": mode, **module.maybe_run(con, lock_id=LOAD_LOCK_ID, forced=True)}
    finally:
        db.close_quietly(con)


def handle_elo(event, connect):
    return handle_manual_step(event, connect, "elo", elo_baseline)


def handle_lineups(event, connect):
    return handle_manual_step(event, connect, "lineups", predicted_lineups)


def handle_ratings(event, context, store, connect):
    """선수 평점 백필 (mode ratings). 원본 적재·적재 뒤 계산은 하지 않는다."""
    try:
        after = ratings_backfill.parse_event(event)
    except ratings_backfill.RatingsEventError as e:
        raise LoadError(str(e)) from None
    con = connect()
    try:
        check_schema(con)
        return ratings_backfill.run(con, store, context, after, LOAD_LOCK_ID)
    finally:
        db.close_quietly(con)


MODES = ("pending", "elo", "lineups", "ratings")


def handler(event, context, *, store=None, connect=db.connect, now=None):
    if isinstance(event, dict) and event.get("mode") == "elo":
        return handle_elo(event, connect)
    if isinstance(event, dict) and event.get("mode") == "lineups":
        return handle_lineups(event, connect)
    store = store or storage.from_env()
    if isinstance(event, dict) and "mode" in event:
        if event["mode"] not in MODES:
            raise LoadError(f"Unknown mode: {event['mode']!r} (known: {', '.join(MODES)})")
        if event["mode"] == "ratings":
            return handle_ratings(event, context, store, connect)
        return handle_pending(event, context, store, connect, now)
    source, key = resolve(event, store)
    con = connect()
    try:
        check_schema(con)
        return after_load(con, context, load_key(con, store, source, key))
    finally:
        db.close_quietly(con)
