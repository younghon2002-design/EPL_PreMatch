"""collect-match-stats: API-Football로 끝난 EPL 경기의 경기 정보·통계·라인업을 받는다 (VPC 밖, DB 접근 없음).

PLAN 9절의 collect-match-stats. 경기 ID 조회(/fixtures?id=) 한 번에 통계와 실제 라인업이 함께 온다.
  1. 날짜 조회(/fixtures?date=, UTC 어제·오늘·내일만 됨)로 EPL(league 39) 경기 중 끝난 것(FT·AET·PEN)을 찾는다
  2. 저장소에 다 온 원본이 아직 없는 경기만 경기 ID로 받는다 (DB가 아니라 저장소의 원본 묶음을 본다)
  3. 받은 응답은 원본 하나(api-football-fixtures)로 묶어 저장한다. 끝나지 않은 경기는 저장하지 않는다
  '받음'은 두 팀 통계와 두 팀 선발 11명씩이 다 온 응답이다. 모자란 응답도 원본에 넣고(빠진 것은 incomplete에 표시) 다음 실행에서
  다시 받는다. 마지막으로 받은 뒤 REFETCH_AFTER가 지나야 다시 부르고, REFETCH_LIMIT번 받아도 모자라면 더 부르지 않는다.
  경기별 호출 실패도 시도로 센다(run.failed의 시각): 실패한 경기도 1시간 뒤에 다시 부르고, 받은 것과 합쳐 REFETCH_LIMIT번이면
  멈춘다. 하루 한도·키 오류처럼 실행 전체를 멈춘 실패는 그 경기 탓이 아니라 세지 않는다
  다 왔는지는 저장된 응답 내용으로 다시 계산하므로 표시가 없는 예전 원본에도 같은 규칙이 적용된다
  경기별 호출이 실패하면(API errors·HTTP 오류·시간 초과·형식) 그 경기만 failed에 남기고 다음 경기로 간다. 하루 한도·키 오류처럼
  다음 호출도 실패할 오류면 남은 호출을 멈춘다(stoppedBy). 받은 것은 저장하고, 실패가 있으면 결과의 status가 failed다.
  날짜 조회가 실패해도 예외를 던지지 않는다: 그 날짜만 failedDates에 남기고, 성공한 날짜의 경기는 그대로 받는다
  묶음의 run에 이번 실행의 결과(실패·멈춤·건너뜀)를 함께 남긴다. 받은 경기가 없어도 status가 failed면 run만 저장한다
  저장된 원본은 UTC 오늘부터 STORED_DAYS_BACK일 전까지의 날짜 폴더만 읽는다(S3 전체를 매번 읽지 않게). 그 기간의 경기는
  날짜 조회·받기·실패가 모두 그 폴더들에 있다. fixtureIds·refetch(옛 경기 수동 재수집)일 때만 전체를 읽는다

event:
    {}                                기본: UTC 어제·오늘 날짜 조회
    {"dates": ["2026-11-07"]}          지정 날짜 조회 (무료 플랜은 어제·오늘·내일만)
    {"fixtureIds": [1557465]}          날짜 조회 없이 경기 ID로 바로 (밀린 경기 재수집)
    {"limit": 10}                      이번 실행의 최대 호출 수 (날짜 조회 포함, 기본 DEFAULT_LIMIT)
    {"refetch": true}                  저장소에 있는 경기도 다시 받는다 (다 왔거나 다시 받기 상한에 닿은 경기 포함)
"""

import logging
import re
import time
from datetime import datetime, timedelta, timezone

from common import api_football as af
from common import config, http, storage
from common.deadline import Deadline

COLLECTOR = "collect-match-stats"
DEFAULT_LIMIT = 15
MAX_LIMIT = 90  # 하루 100회 중 수동 확인·공식 라인업 몫을 남긴다
# 모자란 응답 다시 받기: 통계는 경기 중에도 채워져 종료 직후 대부분 다 오지만, 늦게 채워지는 경우를 몇 시간 기다린다.
# 처음 포함 3번(최대 추가 호출 2회), 1시간 간격. 3번 받아도 모자라면 API에 없는 것으로 보고 멈춘다(수동은 refetch)
REFETCH_LIMIT = 3
REFETCH_AFTER = timedelta(hours=1)
# 저장된 원본을 읽는 기간: 백필 7일 + 1일('내일' 날짜 조회는 경기 전날 폴더에 저장된다)
BACKFILL_DAYS = 7
STORED_DAYS_BACK = BACKFILL_DAYS + 1

log = logging.getLogger(__name__)


def parse_event(event, today):
    event = event or {}
    limit = event.get("limit", DEFAULT_LIMIT)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be 1..{MAX_LIMIT}")
    ids = event.get("fixtureIds")
    dates = event.get("dates")
    if ids is not None:
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and not isinstance(i, bool) and i > 0
                                                            for i in ids):
            raise ValueError("fixtureIds must be a list of positive integers")
        if dates is not None:
            raise ValueError("give either dates or fixtureIds, not both")
        return [], list(dict.fromkeys(ids)), limit
    if dates is None:
        dates = [(today - timedelta(days=1)).isoformat(), today.isoformat()]
    if not isinstance(dates, list) or not dates or not all(
            isinstance(d, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for d in dates):
        raise ValueError("dates must be a list like [\"2026-11-07\"]")
    return list(dict.fromkeys(dates)), [], limit


def summarize(fixture):
    return {"id": fixture["fixture"]["id"], "status": fixture["fixture"]["status"]["short"],
            "kickoff": fixture["fixture"]["date"], "home": fixture["teams"]["home"]["id"],
            "away": fixture["teams"]["away"]["id"]}


def handler(event, context, *, fetch=http.get_json_with_headers, sleep=time.sleep, store=None, now=None, clock=None):
    """now: 이번 실행 시각(원본 키·다시 받기 판단). clock: 경기마다 받은 시각(fetchedAt). 테스트가 고정할 수 있다."""
    if clock is None:
        clock = (lambda: now) if now is not None else (lambda: datetime.now(timezone.utc))
    now = now or clock()
    dates, wanted, limit = parse_event(event, now.date())
    refetch = bool((event or {}).get("refetch"))
    headers = {af.KEY_HEADER: config.require("APIFOOTBALL_KEY")}
    store = store or storage.from_env()
    # 하루 100회인 호출을 쓰기 전에 이번 실행의 저장 자리를 잡는다 (같은 분의 두 번째 실행은 여기서 멈춘다)
    with storage.reserve(store, [storage.raw_key(af.SOURCE, now)]):
        return _collect(dates, wanted, refetch, af.Caller(fetch, sleep, headers, limit, Deadline(context)), store,
                        now, clock)


def stored_dates(today):
    """기본 실행이 읽는 날짜 폴더: 오늘부터 STORED_DAYS_BACK일 전까지."""
    return [today - timedelta(days=n) for n in range(STORED_DAYS_BACK + 1)]


def _collect(dates, wanted, refetch, caller, store, now, clock):
    # fixtureIds(옛 경기일 수 있음)·refetch는 드문 수동 실행이라 전체를 읽는다
    manual = bool(wanted) or refetch
    records = af.stored_fixtures(store, dates=None if manual else stored_dates(now.date()))

    skipped = {"alreadyStored": [], "incompleteWaiting": [], "incompleteGaveUp": [], "notFinished": [],
               "overLimit": [], "overQuota": [], "overTime": [], "afterStop": [], "notFound": [],
               "dateQueryOverLimit": [], "dateQueryOverQuota": [], "dateQueryOverTime": [], "dateQueryAfterStop": []}
    date_queries, failed_dates = {}, []
    for d in dates:
        if caller.budget() <= 0:
            # 남은 호출이 없어 조회하지 못한 날짜도 결과에 남긴다 (collect_lineups와 같은 이름)
            skipped[caller.date_skip_reason()].append(d)
            continue
        what = f"date {d}"
        # 날짜 조회가 실패해도(API errors·HTTP·시간 초과·형식) 그 날짜만 실패로 남기고 다음 날짜로 간다
        try:
            body = caller.get(f"/fixtures?date={d}", what)
            with af.response_shape(what):
                epl = [summarize(f) for f in body["response"] if f["league"]["id"] == af.EPL_LEAGUE_ID]
        except af.CALL_ERRORS as e:
            failed_dates.append(af.date_failure(d, e))
            continue
        date_queries[d] = epl
        wanted.extend(f["id"] for f in epl if f["status"] in af.FINISHED and f["id"] not in wanted)

    fixtures, fetched_at, incomplete, failed = {}, {}, {}, []
    for fixture_id in wanted:
        record = records.get(fixture_id)
        if record is not None and not refetch:
            if record.complete:
                skipped["alreadyStored"].append(fixture_id)
                continue
            if record.attempts >= REFETCH_LIMIT:
                skipped["incompleteGaveUp"].append(fixture_id)
                continue
            if now - record.last_at < REFETCH_AFTER:
                skipped["incompleteWaiting"].append(fixture_id)
                continue
        if caller.budget() <= 0:
            skipped[caller.skip_reason()].append(fixture_id)
            continue
        what = f"fixture {fixture_id}"
        # 이 경기 호출이 실패해도(API errors·HTTP·시간 초과·형식) 그 경기만 실패로 남기고 다음 경기로 간다
        try:
            body = caller.get(f"/fixtures?id={fixture_id}", what)
            at = clock()  # 실행 시작이 아니라 이 경기를 받은 시각 (다시 받기 1시간 간격의 기준)
            with af.response_shape(what):
                fixture = af.fixture_of(body)
                finished = fixture is not None and af.is_finished(fixture)
                missing = af.missing_parts(fixture) if finished else []
        except af.CALL_ERRORS as e:
            # 다시 받기 횟수·간격에 쓰도록 실패한 시각을 남긴다. 이 실패로 실행이 멈췄으면(stopped) 그 경기 시도로 세지 않는다
            failed.append(af.failure(fixture_id, e, clock(), stopped_run=caller.stopped is not None))
            continue
        if fixture is None:
            skipped["notFound"].append(fixture_id)
        elif not finished:
            skipped["notFinished"].append(fixture_id)
        else:
            fixtures[str(fixture_id)] = body
            fetched_at[str(fixture_id)] = at.isoformat()
            if missing:
                incomplete[str(fixture_id)] = missing

    status = af.run_status(failed + failed_dates, caller.stopped, skipped)
    key = None
    # 실패한 실행은 받은 것이 없어도 run을 남긴다 (적재 쪽이 실패를 기록할 수 있게)
    if fixtures or status == "failed":
        key = storage.save_raw(store, af.SOURCE, {
            "fixtures": fixtures, "fetchedAt": fetched_at, "incomplete": incomplete, "dateQueries": date_queries,
            "run": af.run_info(COLLECTOR, status, caller, failed, failed_dates, skipped)}, now)
    result = {"collector": COLLECTOR, "status": status, "key": key,
              "calls": caller.calls, "quota": caller.quota, "saved": sorted(int(i) for i in fixtures),
              "incomplete": {int(k): v for k, v in incomplete.items()}, "failed": failed, "failedDates": failed_dates,
              "stoppedBy": caller.stopped, "skipped": {k: v for k, v in skipped.items() if v},
              "dateQueries": date_queries}
    log.info("collect-match-stats: %d call(s), saved %s, skipped %s, quota %s", caller.calls, result["saved"],
             result["skipped"], caller.quota)
    if result["status"] == "failed":
        log.error("collect-match-stats failed for %s, dates %s (stopped by %s, over time %s); saved what was "
                  "fetched to %s", failed, failed_dates, caller.stopped, skipped["overTime"] + skipped["dateQueryOverTime"], key)
    return result
