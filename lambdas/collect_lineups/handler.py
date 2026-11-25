"""collect-lineups: 킥오프 전 EPL 공식 선발을 API-Football에서 받는다 (VPC 밖, DB 접근 없음).

PLAN 9절 collect-lineups. 실행 주기는 EventBridge 5분 간격(infra/aws/app.yaml cron(0/5))이라, 경기당 확인 횟수는
창 ÷ 간격(기본 35 ÷ 5 = 최대 7회: 킥오프 35·30·…·5분 전)이고 공식 선발을 저장한 경기는 그 뒤로 부르지 않는다.
  1. 경기 목록: UTC 날짜 조회(/fixtures?date=). 창이 걸친 날짜(오늘, 창이 자정을 넘으면 내일)만 보고, 저장해 둔 그 날짜의
     조회가 reuseHours 이내면 다시 부르지 않는다
  2. 대상: EPL 경기 중 아직 시작 전(NS)이고 킥오프가 [지금, 지금 + windowMinutes] 안이며 공식 선발 원본이 아직 없는 것
  3. 대상마다 /fixtures?id= 한 번. 두 팀 모두 선발 11명이 있으면 저장하고, 비었거나 한 팀만이면 저장하지 않는다(다음 실행에 다시)
  4. 경기 ID 응답의 상태·킥오프가 날짜 조회와 다르면(연기·시간 변경) 그 최신 상태를 원본(fixtureUpdates)에 남겨, 다음
     실행부터는 날짜 조회 대신 그것을 쓴다. 날짜를 다시 부르지 않아도 연기된 경기를 계속 부르지 않는다.
     킥오프가 앞당겨져 창에 새로 들어온 경기는 다음 날짜 조회(최대 reuseHours 뒤) 때 안다
  이번 실행에서 새로 얻은 것(날짜 조회·공식 선발·최신 상태)이 있을 때만 원본 하나(api-football-lineups)로 저장한다.
  경기별 호출이 실패하면(API errors·HTTP 오류·시간 초과·형식) 그 경기만 failed에 남기고 다음 경기로 간다. 하루 한도·키 오류처럼
  다음 호출도 실패할 오류면 남은 호출을 멈춘다(stoppedBy). 받은 것은 저장하고, 실패가 있으면 결과의 status가 failed다.
  날짜 조회가 실패해도 예외를 던지지 않는다: 그 날짜만 failedDates에 남기고, 성공한 날짜(또는 재사용한 날짜 조회)로 계속한다.
  묶음의 run에 이번 실행의 결과(실패·멈춤·건너뜀)를 함께 남긴다. 새로 얻은 것이 없어도 status가 failed면 run만 저장한다.
  저장된 경기·날짜 조회는 UTC 어제·오늘 폴더의 원본만 읽는다(S3 목록을 매번 전부 읽지 않게).

event (모두 선택):
    {"windowMinutes": 35}       킥오프까지 이 시간(분) 안의 경기만 (기본 35)
    {"reuseHours": 6}           저장해 둔 날짜 조회를 이 시간까지 다시 쓴다 (기본 6, 0이면 매번 부른다)
    {"limit": 12}               이번 실행의 최대 호출 수 (날짜 조회 포함)
    {"fixtureIds": [1557467]}   날짜 조회·창 없이 이 경기만 확인 (수동 확인용, 시작 전 EPL 경기만 저장)
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from common import api_football as af
from common import config, http, storage
from common.deadline import Deadline

COLLECTOR = "collect-lineups"
# PL 공식 발표는 킥오프 75분 전이지만 API-Football에는 더 늦게 들어온다. 실측(11-21·22): 로컬 2경기는 30분 전엔 없고
# 25분 전에 처음 보였고, AWS 7경기는 30분 전 확인 땐 없고 20분 전 실행에서 저장됐다(API-Football 문서는 20~40분 전).
# 그래서 35분 전부터 5분마다 본다(PLAN 9절, 11-23)
DEFAULT_WINDOW_MINUTES = 35
MAX_WINDOW_MINUTES = 240
# EPL 킥오프는 몇 주 전에 정해지고, 당일 변경(연기)은 경기 ID 응답으로 잡는다(4). 6시간이면 날짜당 하루 4회 정도
DEFAULT_REUSE_HOURS = 6
MAX_REUSE_HOURS = 24
# 같은 시각에 시작하는 경기 최대 10개(마지막 라운드) + 날짜 조회 2회. 호출 간격 6.5초라 12회면 약 72초
DEFAULT_LIMIT = 12
MAX_LIMIT = 40

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    window: timedelta
    reuse: timedelta
    limit: int
    fixture_ids: tuple | None


def _bounded_int(event, name, default, low, high):
    value = event.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{name} must be an integer {low}..{high}")
    return value


def parse_event(event):
    event = event or {}
    window = _bounded_int(event, "windowMinutes", DEFAULT_WINDOW_MINUTES, 1, MAX_WINDOW_MINUTES)
    reuse = _bounded_int(event, "reuseHours", DEFAULT_REUSE_HOURS, 0, MAX_REUSE_HOURS)
    limit = _bounded_int(event, "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
    ids = event.get("fixtureIds")
    if ids is not None:
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and not isinstance(i, bool) and i > 0
                                                            for i in ids):
            raise ValueError("fixtureIds must be a list of positive integers")
        ids = tuple(dict.fromkeys(ids))
    return Settings(timedelta(minutes=window), timedelta(hours=reuse), limit, ids)


def _at(value):
    return datetime.fromisoformat(value)


def known_state(store, today):
    """UTC 어제·오늘 원본에서: 공식 선발을 저장한 경기 ID, 날짜별 가장 최근 날짜 조회 (시각, 요약), 경기별 가장 최근 상태."""
    stored, queries, updates = set(), {}, {}
    for key in storage.keys_of(store, af.LINEUPS_SOURCE, [today - timedelta(days=1), today]):
        bundle = storage.load_raw(store, key)
        stored.update(int(i) for i in bundle.get("fixtures") or {})
        for day, queried_at in (bundle.get("dateQueriedAt") or {}).items():
            at = _at(queried_at)
            if day not in queries or at > queries[day][0]:
                queries[day] = (at, bundle["dateQueries"][day])
        for fixture_id, latest in (bundle.get("fixtureUpdates") or {}).items():
            fixture_id = int(fixture_id)
            if fixture_id not in updates or _at(latest["at"]) > _at(updates[fixture_id]["at"]):
                updates[fixture_id] = latest
    return stored, queries, updates


def handler(event, context, *, fetch=http.get_json_with_headers, sleep=time.sleep, store=None, clock=None):
    clock = clock or (lambda: datetime.now(timezone.utc))
    now = clock()
    settings = parse_event(event)
    headers = {af.KEY_HEADER: config.secret("APIFOOTBALL_KEY")}
    store = store or storage.from_env()
    # 하루 100회인 호출을 쓰기 전에 이번 실행의 저장 자리를 잡는다 (같은 분의 두 번째 실행은 여기서 멈춘다)
    with storage.reserve(store, [storage.raw_key(af.LINEUPS_SOURCE, now)]):
        return _collect(settings, af.Caller(fetch, sleep, headers, settings.limit, Deadline(context)), store,
                        clock, now)


def _collect(settings, caller, store, clock, now):
    stored, queries, updates = known_state(store, now.date())
    get = caller.get

    skipped = {"alreadyStored": [], "overLimit": [], "overQuota": [], "overTime": [], "afterStop": [],
               "noLineupYet": [], "partialLineup": [], "started": [], "notScheduled": [], "notEpl": [], "notFound": [],
               "dateQueryOverLimit": [], "dateQueryOverQuota": [], "dateQueryOverTime": [], "dateQueryAfterStop": []}
    new_queries, new_queried_at, reused, failed_dates = {}, {}, [], []
    expected = {}
    if settings.fixture_ids is not None:
        wanted = list(settings.fixture_ids)
    else:
        window_end = now + settings.window
        listed = {}  # 경기 ID → (정보 시각, 요약). 날짜 조회보다 나중에 본 경기 ID 응답이 이긴다
        for day in sorted({now.date(), window_end.date()}):
            day = day.isoformat()
            cached = queries.get(day)
            if cached is not None and now - cached[0] <= settings.reuse:
                queried_at, summaries = cached
                reused.append(day)
            elif caller.budget() <= 0:
                skipped[caller.date_skip_reason()].append(day)
                continue
            else:
                what = f"date {day}"
                # 날짜 조회가 실패해도(API errors·HTTP·시간 초과·형식) 그 날짜만 실패로 남기고 다음 날짜로 간다
                try:
                    body = get(f"/fixtures?date={day}", what)
                    queried_at = clock()
                    with af.response_shape(what):
                        summaries = [af.summary(f) for f in body["response"]
                                     if f["league"]["id"] == af.EPL_LEAGUE_ID]
                        for s in summaries:
                            _at(s["kickoff"])
                except af.CALL_ERRORS as e:
                    failed_dates.append(af.date_failure(day, e))
                    continue
                new_queries[day], new_queried_at[day] = summaries, queried_at.isoformat()
            for s in summaries:
                info = (queried_at, s)
                latest = updates.get(s["id"])
                # 경기 ID 응답은 같은 실행의 날짜 조회보다 뒤에 받으므로 시각이 같아도 더 새것이다
                if latest is not None and _at(latest["at"]) >= queried_at:
                    info = (_at(latest["at"]), latest)
                if s["id"] not in listed or info[0] > listed[s["id"]][0]:
                    listed[s["id"]] = info
        targets = sorted((s for _, s in listed.values()
                          if s["status"] == af.NOT_STARTED and now <= _at(s["kickoff"]) <= window_end),
                         key=lambda s: (_at(s["kickoff"]), s["id"]))
        wanted = [s["id"] for s in targets]
        expected = {s["id"]: s for s in targets}

    fixtures, fetched_at, fixture_updates, checked, failed = {}, {}, {}, [], []
    for fixture_id in wanted:
        if fixture_id in stored:
            skipped["alreadyStored"].append(fixture_id)
            continue
        if caller.budget() <= 0:
            skipped[caller.skip_reason()].append(fixture_id)
            continue
        what = f"fixture {fixture_id}"
        # 이 경기 호출이 실패해도(API errors·HTTP·시간 초과·형식) 그 경기만 실패로 남기고 다음 경기로 간다
        try:
            body = get(f"/fixtures?id={fixture_id}", what)
            at = clock()
            with af.response_shape(what):
                fixture = af.fixture_of(body)
                league = fixture and fixture["league"]["id"]
                latest = fixture and af.summary(fixture)
                kickoff = fixture and _at(latest["kickoff"])
                state = fixture and af.lineup_state(fixture)
        except af.CALL_ERRORS as e:
            failed.append(af.failure(fixture_id, e, clock(), stopped_run=caller.stopped is not None))
            continue
        if fixture is None:
            skipped["notFound"].append(fixture_id)
            continue
        if league != af.EPL_LEAGUE_ID:
            skipped["notEpl"].append(fixture_id)
            continue
        before = expected.get(fixture_id)
        if before is not None and (latest["status"], kickoff) != (before["status"], _at(before["kickoff"])):
            fixture_updates[str(fixture_id)] = {**latest, "at": at.isoformat()}
        checked.append({"id": fixture_id, "status": latest["status"], "kickoff": latest["kickoff"],
                        "minutesBeforeKickoff": round((kickoff - at).total_seconds() / 60), "lineup": state})
        if latest["status"] != af.NOT_STARTED:
            skipped["started" if latest["status"] in af.STARTED else "notScheduled"].append(fixture_id)
        elif state == "complete":
            fixtures[str(fixture_id)] = body
            fetched_at[str(fixture_id)] = at.isoformat()
        else:
            skipped["noLineupYet" if state == "empty" else "partialLineup"].append(fixture_id)

    status = af.run_status(failed + failed_dates, caller.stopped, skipped)
    key = None
    # 실패한 실행은 새로 얻은 것이 없어도 run을 남긴다 (적재 쪽이 실패를 기록할 수 있게)
    if fixtures or new_queries or fixture_updates or status == "failed":
        key = storage.save_raw(store, af.LINEUPS_SOURCE, {
            "fixtures": fixtures, "fetchedAt": fetched_at, "dateQueries": new_queries,
            "dateQueriedAt": new_queried_at, "fixtureUpdates": fixture_updates,
            "run": af.run_info(COLLECTOR, status, caller, failed, failed_dates, skipped)}, now)
    result = {"collector": COLLECTOR, "status": status, "key": key,
              "calls": caller.calls, "quota": caller.quota, "saved": sorted(int(i) for i in fixtures),
              "failed": failed, "failedDates": failed_dates, "stoppedBy": caller.stopped, "checked": checked,
              "skipped": {k: v for k, v in skipped.items() if v},
              "dateQueries": {"queried": sorted(new_queries), "reused": reused},
              "fixtureUpdates": sorted(int(i) for i in fixture_updates)}
    log.info("collect-lineups: %d call(s), saved %s, skipped %s, quota %s", caller.calls, result["saved"],
             result["skipped"], caller.quota)
    if result["status"] == "failed":
        log.error("collect-lineups failed for %s, dates %s (stopped by %s, over time %s); saved what was fetched "
                  "to %s", failed, failed_dates, caller.stopped, skipped["overTime"] + skipped["dateQueryOverTime"],
                  key)
    return result
