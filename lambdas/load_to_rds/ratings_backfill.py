"""mode ratings: 저장된 api-football-fixtures 원본으로 선수 평점만 쓴다 (V17 백필, docs/intent/stage-best-xi-ratings.md 9).

event:
    {"mode": "ratings"}                      api-football-fixtures 원본 모두, 오래된 것부터
    {"mode": "ratings", "after": "<키>"}      그 키 다음 원본부터 (시간이 모자라 멈춘 실행을 이어 할 때, 결과의 next)

- 평점 표만 쓴다. 경기는 읽기만 해서 찾는다(api_football.find_match): matches.apifootball_fixture_id·match_stats·lineups·
  players.apifootball_id는 바꾸지 않고 예상 선발 재계산(after_load)도 돌지 않는다. 쓰기 규칙은 평소 적재와 같다
  (player_ratings.write: 팀 단위, 더 새롭거나 같은 fetched_at만 덮는다. 그래서 다시 돌려도 결과가 같다)
- 원본마다 자기 트랜잭션 + 적재 잠금(handler.LOAD_LOCK_ID). 읽거나 파싱할 수 없는 원본은 건너뛰고 badKeys로 알린다
- 남은 실행 시간이 MIN_SECONDS_PER_KEY보다 적으면 새 원본을 시작하지 않고 next(다음 실행 event)를 알린다
- collection_runs에 실행 1행(source load-ratings). details에 key·skippedBy를 넣지 않는다: pending의 '완료' 판정,
  noFplStarters 다시 적재, 예상 선발의 입력 판정은 원본 적재 행(details.key)만 보므로 이 행에 흔들리지 않는다.
  status: success(모두 끝, 문제 없음) / partial(next가 남음, badKeys, 평점 쓰기 오류) / failed(예외, 다시 던진다)
"""

import logging

from common import api_football as af
from common import db, runs, storage
from load_to_rds import api_football, player_ratings
from load_to_rds.base import ParseError, SkipCounter

log = logging.getLogger(__name__)

MODE = "ratings"
SOURCE = "load-ratings"
EVENT_KEYS = frozenset({"mode", "after"})
# 가장 큰 원본(수동 가져오기 94경기, 3.8MB)이 로컬에서 수 초. RDS 왕복을 넉넉히 잡는다 (pending과 같은 값)
MIN_SECONDS_PER_KEY = 120
MAX_ERROR_LENGTH = 300


class RatingsEventError(ValueError):
    pass


def parse_event(event):
    """after(키 또는 None). 잘못된 값은 DB에 연결하기 전에 거른다."""
    unknown = sorted(set(event) - EVENT_KEYS)
    if unknown:
        raise RatingsEventError(f"Unknown ratings event field: {', '.join(unknown)} "
                                f"(known: {', '.join(sorted(EVENT_KEYS))})")
    after = event.get("after")
    if after is not None:
        try:
            source = storage.source_of(after)
        except storage.StorageError:
            source = None
        if source != af.SOURCE:
            raise RatingsEventError(f"after must be a {af.SOURCE} raw key, got {after!r}")
    return after


def _remaining_seconds(context):
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    return None if remaining is None else remaining() / 1000


def write_key(con, rows):
    """원본 하나의 평점 (트랜잭션 안). (ratingCheck, 오류 문장 또는 None, 경기를 못 찾은 이유별 수)."""
    teams = api_football.team_map(con)
    skipped = SkipCounter()
    resolved = []
    for row in sorted(rows, key=lambda r: r.fetched_at):
        found = api_football.find_match(con, row, teams, skipped)
        if found is not None:
            match_id, home, away, _ = found
            resolved.append((row, match_id, home, away))
    check, error = player_ratings.write(con, resolved, SkipCounter())
    return check, error, skipped.counts


def _add(total, check):
    for k in player_ratings.COUNTS:
        total[k] += check[k]
    for reason, n in check["issues"].items():
        total["issues"][reason] = total["issues"].get(reason, 0) + n


def run(con, store, context, after, lock_id):
    keys = [k for k in storage.keys_of(store, af.SOURCE) if after is None or k > after]
    run_id = runs.start(con, SOURCE, {"mode": MODE, "after": after})
    total = player_ratings.empty_check()
    not_found, bad_keys, failed_keys = {}, [], []
    loaded = []
    try:
        for key in keys:
            remaining = _remaining_seconds(context)
            if remaining is not None and remaining < MIN_SECONDS_PER_KEY:
                break
            try:
                rows = api_football.parse_bundle(api_football.read_bundle(store, key))
            # AttributeError: 파서는 모양 오류를 ParseError로 바꾸지만, 빠진 자리가 있어도 원본 하나가 백필 전체를 멈추지 않게
            except (ParseError, storage.StorageError, ValueError, AttributeError) as e:
                bad_keys.append({"key": key, "error": f"{type(e).__name__}: {e}"[:MAX_ERROR_LENGTH]})
                loaded.append(key)
                continue
            with db.transaction(con):
                con.run("SELECT pg_advisory_xact_lock(:id)", id=lock_id)
                check, error, skipped = write_key(con, rows)
            _add(total, check)
            for reason, n in skipped.items():
                not_found[reason] = not_found.get(reason, 0) + n
            if error:
                failed_keys.append({"key": key, "error": error})
            loaded.append(key)
    except Exception as e:
        log.error("Ratings backfill failed at %s: %s: %s", keys[len(loaded)] if len(loaded) < len(keys) else None,
                  type(e).__name__, e)
        try:
            runs.finish(con, run_id, "failed", total["rows"], f"{type(e).__name__}: {e}",
                        {"mode": MODE, "after": after, "loaded": len(loaded)})
        except Exception as finish_error:  # noqa: BLE001 - 기록 실패가 원래 오류를 가리지 않게
            log.warning("Could not record run %s as failed: %s", run_id, finish_error)
        raise

    left = len(keys) - len(loaded)
    last = loaded[-1] if loaded else after
    next_event = ({"mode": MODE, **({"after": last} if last else {})}) if left else None
    problems = []
    if left:
        problems.append(f"stopped for Lambda time with {left} raw file(s) left; run again with {next_event}")
    if bad_keys:
        problems.append(f"{len(bad_keys)} raw file(s) could not be read")
    if failed_keys:
        problems.append(f"ratings write failed for {len(failed_keys)} raw file(s): {failed_keys[0]['error']}")
    status = "partial" if problems else "success"
    details = {"mode": MODE, "after": after, "keys": len(keys), "loaded": len(loaded), "left": left,
               "lastKey": last, "ratingCheck": total, "matchNotFound": not_found, "badKeys": bad_keys,
               "ratingsFailed": failed_keys}
    runs.finish(con, run_id, status, total["rows"], "; ".join(problems) or None, details)
    if problems:
        log.warning("Ratings backfill finished %s: %s", status, "; ".join(problems))
    log.info("Ratings backfill: %s", details)
    return {"mode": MODE, "status": status, "runId": run_id, "next": next_event, **details}
