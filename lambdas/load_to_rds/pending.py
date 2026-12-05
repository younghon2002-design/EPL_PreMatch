"""pending 모드: 최근 days일 원본 가운데 아직 적재하지 않은 것을 README 적재 순서대로 적재한다 (8단계 예약 실행·세션 시작).

event: {"mode": "pending", "days": 2, "entryPoint": "schedule"}   days 1..60(기본 2), entryPoint는 로그에만 쓴다
       "sources": ["model-predictions", ...]를 주면 그 원본 종류만 본다(9-a: 팀원 모델 결과만 넓은 창으로 적재할 때.
       창을 넓히면 다른 증분 원본의 오래된 미적재 키까지 적재되므로). 순서는 그래도 LOAD_ORDER다

원본마다 collection_runs.details.key로 상태를 본다:
    완료   적재가 끝까지 돈 실행이 있음(details.skippedBy가 있다: success·partial, 수집 실패라 넣은 것이 없는 failed 포함)
    시도   적재 예외로 끝난 failed, 또는 STALE_RUNNING_MINUTES보다 오래 running인 행(시간 초과·강제 종료).
           마지막 완료 뒤 시도가 MAX_ATTEMPTS번이면 포기하고(gaveUp) 수동 적재를 기다린다
    진행 중 STALE_RUNNING_MINUTES 안의 running 행: 다른 적재가 하고 있으니 건너뛴다

source마다 고르는 원본:
    스냅숏(SNAPSHOT_SOURCES, 매번 전체를 받는다)  가장 최근 완료보다 새 원본 가운데 가장 최근 하나만
                                                  (football-data-uk-history는 과거 15시즌 묶음 하나가 스냅숏이다.
                                                  model-ratings·simulation·performance는 가장 새 결과만 화면에 쓴다.
                                                  fpl-best-xi는 누적 묶음이라 가장 새 것에 저장한 라운드가 다 있다)
    증분(그 밖: fpl-history, api-football-*, model-predictions)  완료되지 않은 원본 모두, 시각 순
    다시 적재(api-football-fixtures)              마지막 완료에 warnings.noFplStarters가 있었고 그 뒤에 fpl-history 적재가
                                                  끝났으면 다시 적재한다 (PLAN 9절 'fpl-history 적재 뒤 그날 API 원본 다시 적재'를
                                                  실제로 FPL 선발이 비었던 묶음으로 좁힌 것)

남은 실행 시간이 MIN_SECONDS_PER_KEY보다 적으면 새 원본을 시작하지 않고 남은 수를 pendingLeft로 알린다.
끝나면 요약 로그 한 줄(load_batch)을 남긴다: 적재 예외가 있으면 ERROR, 포기·남은 원본·오래된 running이 있으면 WARNING.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import pg8000.native

from common import storage

log = logging.getLogger(__name__)

# 선수 정보(12-1)는 FPL 선수(fpl-bootstrap: 생년월일·known_name·합류일) 뒤에 둔다. 팀 명단 두 종은 football-data(생년월일·국적)
# 먼저: API-Football weak 짝의 나이 확인이 FPL 생년월일이 없을 때 football-data 값을 쓴다. 위키데이터는 football-data
# 생년월일로도 짝을 확인하므로 그 뒤. wikidata-careers·wiki-transfers는 증분이다(팀·창 일부만 담은 묶음이 와도 앞 묶음을
# 건너뛰지 않게). 베스트 11(fpl-best-xi, V17)은 선수(fpl-bootstrap) 뒤
LOAD_ORDER = ("football-data-matches", "football-data-standings", "fpl-bootstrap", "fpl-fixtures", "fpl-best-xi",
              "fpl-history", "football-data-uk-e0", "football-data-uk-history", "api-football-fixtures",
              "api-football-lineups", "football-data-teams", "api-football-squads", "wikidata-careers", "wiki-transfers",
              "news", "model-predictions", "model-ratings", "model-simulation", "model-performance")
SNAPSHOT_SOURCES = frozenset({"football-data-matches", "football-data-standings", "fpl-bootstrap", "fpl-fixtures",
                              "fpl-best-xi", "football-data-uk-e0", "football-data-uk-history", "football-data-teams",
                              "model-ratings", "model-simulation", "model-performance"})
HISTORY_SOURCE = "fpl-history"
RELOAD_SOURCE = "api-football-fixtures"
RELOAD_WARNING = "noFplStarters"

DAYS = (2, 1, 60)  # (기본, 최소, 최대)
ENTRY_POINTS = ("manual", "schedule", "session-start")
EVENT_KEYS = frozenset({"mode", "days", "entryPoint", "sources"})
MAX_ATTEMPTS = 3
MIN_SECONDS_PER_KEY = 120
STALE_RUNNING_MINUTES = 15


class PendingEventError(ValueError):
    pass


def parse_event(event):
    """(days, entryPoint, sources). sources는 LOAD_ORDER 안의 이름 목록(없으면 None = 모두). 잘못된 값은 DB에 연결하기 전에 거른다."""
    unknown = sorted(set(event) - EVENT_KEYS)
    if unknown:
        raise PendingEventError(f"Unknown pending event field: {', '.join(unknown)} (known: {', '.join(sorted(EVENT_KEYS))})")
    days = event.get("days", DAYS[0])
    if isinstance(days, bool) or not isinstance(days, int) or not DAYS[1] <= days <= DAYS[2]:
        raise PendingEventError(f"days must be an integer {DAYS[1]}..{DAYS[2]}")
    entry_point = event.get("entryPoint", ENTRY_POINTS[0])
    if entry_point not in ENTRY_POINTS:
        raise PendingEventError(f"entryPoint must be one of {', '.join(ENTRY_POINTS)}")
    sources = event.get("sources")
    if sources is not None:
        if (not isinstance(sources, list) or not sources or not all(isinstance(s, str) for s in sources)
                or len(set(sources)) != len(sources)):
            raise PendingEventError("sources must be a non-empty list of distinct source names")
        unknown = sorted(set(sources) - set(LOAD_ORDER))
        if unknown:
            raise PendingEventError(f"Unknown source in sources: {', '.join(unknown)} (known: {', '.join(LOAD_ORDER)})")
        sources = [s for s in LOAD_ORDER if s in sources]
    return days, entry_point, sources


def window_dates(days, now):
    today = now.astimezone(timezone.utc).date()
    return [today - timedelta(days=i) for i in range(days - 1, -1, -1)]


@dataclass
class KeyState:
    done_run: int | None = None      # 마지막 완료 run_id
    no_fpl: int = 0                  # 그 완료의 warnings.noFplStarters
    attempts: int = 0                # 마지막 완료 뒤 실패·오래된 running 수
    in_progress: bool = False


def key_states(con, keys):
    """{key: KeyState}. 한 번도 적재하지 않은 키는 없다."""
    if not keys:
        return {}
    rows = con.run(
        "SELECT details->>'key', run_id, status, details ? 'skippedBy', "
        "started_at < now() - make_interval(mins => :stale), "
        "COALESCE((details->'warnings'->>'noFplStarters')::int, 0) "
        "FROM collection_runs WHERE details->>'key' = ANY(:keys) ORDER BY run_id",
        keys=list(keys), stale=STALE_RUNNING_MINUTES)
    states = {}
    for key, run_id, status, completed, stale, no_fpl in rows:
        state = states.setdefault(key, KeyState())
        if completed:
            state.done_run, state.no_fpl, state.attempts, state.in_progress = run_id, no_fpl, 0, False
        elif status == "running" and not stale:
            state.in_progress = True
        else:  # 적재 예외로 끝난 failed, 끝나지 않고 오래된 running
            state.attempts += 1
    return states


def latest_history_run(con):
    rows = con.run("SELECT max(run_id) FROM collection_runs WHERE details ? 'skippedBy' "
                   "AND details->>'key' LIKE :prefix", prefix=f"raw/{HISTORY_SOURCE}/%")
    return rows[0][0]


def stale_running(con):
    return con.run("SELECT count(*) FROM collection_runs WHERE status = 'running' "
                   "AND started_at < now() - make_interval(mins => :stale)", stale=STALE_RUNNING_MINUTES)[0][0]


@dataclass
class Plan:
    keys: list = field(default_factory=list)      # (key, reload?)
    gave_up: list = field(default_factory=list)


def plan_source(con, source, keys):
    states = key_states(con, keys)
    plan = Plan()
    done = [k for k in keys if k in states and states[k].done_run is not None]
    if source in SNAPSHOT_SOURCES:
        newest_done = max(done, default=None)
        candidates = [k for k in keys if k not in done and (newest_done is None or k > newest_done)]
    else:
        candidates = [k for k in keys if k not in done]
    open_ = []
    for key in candidates:
        state = states.get(key, KeyState())
        if state.in_progress:
            continue
        (plan.gave_up if state.attempts >= MAX_ATTEMPTS else open_).append(key)
    if source in SNAPSHOT_SOURCES:
        # 더 새 원본을 적재하면 오래된 스냅숏의 포기는 의미가 없다
        open_ = open_[-1:]
        plan.gave_up = [k for k in plan.gave_up if not open_ or k > open_[0]]
    chosen = [(k, False) for k in open_]
    if source == RELOAD_SOURCE:
        history_run = latest_history_run(con)
        for key in done:
            state = states[key]
            if history_run is not None and state.no_fpl > 0 and history_run > state.done_run and not state.in_progress:
                if state.attempts >= MAX_ATTEMPTS:
                    plan.gave_up.append(key)
                else:
                    chosen.append((key, True))
    plan.keys = sorted(chosen)
    return plan


def remaining_seconds(context):
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    return None if remaining is None else remaining() / 1000


def run(con, store, load, days, entry_point, context=None, now=None, sources=None):
    """load(source, key) → load_key 결과 dict(실패하면 예외). 요약 dict를 돌려준다. sources가 있으면 그 원본 종류만."""
    dates = window_dates(days, now or datetime.now(timezone.utc))
    results, failed_keys, gave_up = [], [], []
    pending_left = 0
    stopped = None
    for source in (sources or LOAD_ORDER):
        keys = storage.keys_of(store, source, dates)
        plan = plan_source(con, source, keys)
        gave_up.extend(plan.gave_up)
        if stopped:
            pending_left += len(plan.keys)
            continue
        for i, (key, reload) in enumerate(plan.keys):
            left = remaining_seconds(context)
            if left is not None and left < MIN_SECONDS_PER_KEY:
                stopped = f"less than {MIN_SECONDS_PER_KEY}s left"
                pending_left += len(plan.keys) - i
                break
            try:
                result = load(source, key)
            except pg8000.native.InterfaceError as e:
                # 연결이 끊기면 다음 원본도 실패한다: 멈추고 다음 실행이 이어 받는다
                failed_keys.append(key)
                stopped = f"connection lost: {type(e).__name__}"
                pending_left += len(plan.keys) - i - 1
                break
            except Exception:  # noqa: BLE001 - 원본 하나의 실패(load_key가 로그·collection_runs에 남김)가 묶음을 멈추지 않게
                failed_keys.append(key)
                continue
            results.append({"source": source, "key": key, "status": result["status"],
                            "upserted": result.get("upserted"), "reload": reload})
    counts = {status: sum(1 for r in results if r["status"] == status) for status in ("success", "partial", "failed")}
    summary = {"entryPoint": entry_point, "days": days, "sources": sources, "loaded": len(results),
               "success": counts["success"],
               "partial": counts["partial"], "collectorFailed": counts["failed"],
               "reloaded": sum(1 for r in results if r["reload"]), "failed": len(failed_keys),
               "gaveUp": len(gave_up), "pendingLeft": pending_left, "staleRunning": stale_running(con),
               "stoppedBy": stopped}
    if failed_keys:
        level, status = logging.ERROR, "failed"
    elif gave_up or pending_left or summary["staleRunning"] or stopped:
        level, status = logging.WARNING, "partial"
    else:
        level, status = logging.INFO, "success"
    log.log(level, "load_batch %s", json.dumps(summary, ensure_ascii=False), extra={"loadBatch": summary})
    return {"mode": "pending", "status": status, **summary, "results": results, "failedKeys": failed_keys,
            "gaveUpKeys": sorted(gave_up)}
