"""collect-match-stats: API-Football로 끝난 EPL 경기의 경기 정보·통계·라인업을 받는다 (VPC 밖, DB 접근 없음).

PLAN 9절의 collect-match-stats. 경기 ID 조회(/fixtures?id=) 한 번에 통계와 실제 라인업이 함께 온다.
  1. 날짜 조회(/fixtures?date=, UTC 어제·오늘·내일만 됨)로 EPL(league 39) 경기 중 끝난 것(FT·AET·PEN)을 찾는다
  2. 7일 백필(backfill.py): 저장소의 football-data 원본으로 지난 7일의 놓친 경기를 찾아, 저장된 API-Football 원본에서
     경기 ID를 알면 그 ID로, 모르면 번호 추정으로 받는다(추정 응답은 확인을 통과해야만 저장)
  3. 저장소에 다 온 원본이 아직 없는 경기만 경기 ID로 받는다 (DB가 아니라 저장소의 원본 묶음을 본다)
  4. 받은 응답은 원본 하나(api-football-fixtures)로 묶어 저장한다. 끝나지 않은 경기는 저장하지 않는다
  호출 순서: 날짜 조회 → 날짜 조회로 찾은 경기 → 백필(ID를 아는 경기) → 백필(번호 추정). limit·남은 하루 호출 수·
  남은 시간 규칙이 모두 걸리고, 번호 추정 호출은 따로 estimateLimit까지만 한다
  '받음'은 두 팀 통계와 두 팀 선발 11명씩이 다 온 응답이다. 모자란 응답도 원본에 넣고(빠진 것은 incomplete에 표시) 다음 실행에서
  다시 받는다. 마지막으로 받은 뒤 REFETCH_AFTER가 지나야 다시 부르고, REFETCH_LIMIT번 받아도 모자라면 더 부르지 않는다.
  경기별 호출 실패도 시도로 센다(run.failed의 시각): 실패한 경기도 1시간 뒤에 다시 부르고, 받은 것과 합쳐 REFETCH_LIMIT번이면
  멈춘다. 하루 한도·키 오류처럼 실행 전체를 멈춘 실패는 그 경기 탓이 아니라 세지 않는다.
  받았지만 저장하지 않은 응답(빈 응답, 끝나지 않은 경기, 확인을 통과하지 못한 추정 응답)도 묶음의 unsaved에 남겨 시도로 센다.
  그래서 같은 ID는 한 실행에 한 번, 읽는 기간 안에서 최대 REFETCH_LIMIT번 불린다(refetch=true면 이 규칙을 보지 않는다)
  다 왔는지는 저장된 응답 내용으로 다시 계산하므로 표시가 없는 예전 원본에도 같은 규칙이 적용된다
  경기별 호출이 실패하면(API errors·HTTP 오류·시간 초과·형식) 그 경기만 failed에 남기고 다음 경기로 간다. 하루 한도·키 오류처럼
  다음 호출도 실패할 오류면 남은 호출을 멈춘다(stoppedBy). 받은 것은 저장하고, 실패가 있으면 결과의 status가 failed다.
  날짜 조회가 실패해도 예외를 던지지 않는다: 그 날짜만 failedDates에 남기고, 성공한 날짜의 경기는 그대로 받는다
  묶음의 run에 이번 실행의 결과(실패·멈춤·건너뜀)를 함께 남긴다. 받은 경기가 없어도 status가 failed면 run만 저장한다
  킥오프 24시간 뒤 다시 받기(late_refetch_due, 팀원 요청 11-25): 다 온 통계를 킥오프 6시간 안에 받은 경기는 킥오프
  24시간~7일 사이에 한 번 더 받는다(xG 사후 수정). 처음 받는 경기(번호 추정 포함) 뒤에 부르고, 모자란 응답은 저장하지 않으며(unsaved
  lateIncomplete), 앞에 받은 다 온 응답에 두 팀 xG가 있었는데 늦은 응답에 없어도 저장하지 않는다(unsaved lateNoXg,
  7-1 리뷰 L1: 통계 목록은 있고 xG만 빠진 응답이 xG를 지우지 않게). 늦은 시도는 2번까지 1시간 간격.
  날짜 조회로 찾은 경기와 백필(ID를 아는 경기) 모두에 걸린다.
  늦은 재수집 호출만 실패했으면(이미 완전한 통계가 있다) 실행은 failed가 아니라 partial(WARNING 로그, 알람 없음, run.problem).
  같은 실행의 다른 호출 실패·멈춤·시간 부족·백필 문제가 있으면 지금처럼 failed
  저장된 원본은 UTC 오늘부터 STORED_DAYS_BACK일 전까지의 날짜 폴더만 읽는다(S3 전체를 매번 읽지 않게). 그 기간의 경기는
  날짜 조회·받기·실패가 모두 그 폴더들에 있다. fixtureIds·refetch(옛 경기 수동 재수집)일 때만 전체를 읽는다

event:
    {}                                기본: UTC 어제·오늘 날짜 조회 + 7일 백필
    {"dates": ["2026-11-07"]}          지정 날짜 조회 (무료 플랜은 어제·오늘·내일만)
    {"fixtureIds": [1557465]}          날짜 조회·백필 없이 경기 ID로 바로 (밀린 경기 재수집)
    {"limit": 10}                      이번 실행의 최대 호출 수 (날짜 조회·백필 포함, 기본 DEFAULT_LIMIT)
    {"refetch": true}                  저장소에 있는 경기도 다시 받는다 (다 왔거나 다시 받기 상한에 닿은 경기 포함). 백필 없음
    {"backfillDays": 7}                백필 기간(일), 0이면 백필 안 함 (기본·최대 7)
    {"estimateLimit": 10}              번호 추정 호출 상한 (기본 10, 0..30)
"""

import logging
import re
import time
from datetime import datetime, timedelta, timezone

from collect_match_stats import backfill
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
# 킥오프 24시간 뒤 한 번 더 받기 (팀원 요청 11-25): API-Football이 xG를 나중에 고치는 경우가 있다(11-07 아스널-헐·
# 풀럼-뉴캐슬, 예측 차이 최대 0.3%p). 다 온 통계를 킥오프 6시간 안에 받았고 그 뒤로 다 온 응답이 없는 경기를
# 킥오프 24시간~7일 사이에 부른다. 늦은 시도(받기·실패·모자란 응답)는 2번까지, 1시간 간격. 처음 받는 경기보다 뒤에 부른다
LATE_AFTER = timedelta(hours=24)
LATE_EARLY_WITHIN = timedelta(hours=6)
LATE_UNTIL = timedelta(days=backfill.DEFAULT_DAYS)
LATE_LIMIT = 2
# 저장된 원본을 읽는 기간: 백필 7일 + 1일('내일' 날짜 조회는 경기 전날 폴더에 저장된다)
BACKFILL_DAYS = backfill.DEFAULT_DAYS
STORED_DAYS_BACK = BACKFILL_DAYS + 1
# 백필에서 찾지 못한 경기의 이유 중 실행을 failed로 만드는 것 (load-to-rds도 collection_runs 이유에 쓰므로 common에 둔다)
FAILING_MISSING = af.BACKFILL_FAILING_MISSING
# 3번 시도해 포기한 경기 (실행 failed). 결과의 missing 항목에 그 ID와 수동 복구 명령(recover)을 남긴다.
# 수동 fixtureIds에도 다시 받기 규칙이 걸려 포기한 ID는 refetch=true를 함께 줘야 부른다
GAVE_UP = frozenset({"fetchGaveUp", "probeGaveUp", "estimateMismatchGaveUp"})


def recover_command(fixture_ids):
    """포기한 경기를 수동으로 받는 run_local 인자 (README와 같은 문장)."""
    return f"--set fixtureIds=[{','.join(str(i) for i in fixture_ids)}] --set refetch=true"


def missing_entry(target, reason, fixture_ids=()):
    """backfill.missing 항목. 포기한 경기면 그 ID(fixtures)와 복구 명령(recover)을 함께 남긴다."""
    entry = target.describe(reason)
    if fixture_ids:
        entry["fixtures"] = list(fixture_ids)
        if reason in GAVE_UP:
            entry["recover"] = recover_command(fixture_ids)
    return entry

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


def _bounded(event, name, default, low, high):
    value = event.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{name} must be an integer {low}..{high}")
    return value


def parse_backfill(event):
    """(백필 기간 일수, 번호 추정 호출 상한)."""
    event = event or {}
    return (_bounded(event, "backfillDays", backfill.DEFAULT_DAYS, 0, backfill.DEFAULT_DAYS),
            _bounded(event, "estimateLimit", backfill.DEFAULT_ESTIMATE_LIMIT, 0, backfill.MAX_ESTIMATE_LIMIT))


def summarize(fixture):
    return {"id": fixture["fixture"]["id"], "status": fixture["fixture"]["status"]["short"],
            "kickoff": fixture["fixture"]["date"], "home": fixture["teams"]["home"]["id"],
            "away": fixture["teams"]["away"]["id"]}


def retry_state(record, now):
    """저장된 시도 기록으로 이 경기를 지금 부를지. 부르면 None, 아니면 이유:
    'alreadyStored'(다 온 응답이 있음) / 'gaveUp'(받기·실패 합쳐 REFETCH_LIMIT번) / 'waiting'(마지막 시도 뒤 REFETCH_AFTER 전)."""
    if record is None:
        return None
    if record.complete:
        return "alreadyStored"
    if record.attempts >= REFETCH_LIMIT:
        return "gaveUp"
    if now - record.last_at < REFETCH_AFTER:
        return "waiting"
    return None


def late_refetch_due(record, now):
    """다 온 응답이 있는 경기를 지금 한 번 더 받을지 (킥오프 24시간 뒤, 규칙은 LATE_AFTER 위 설명)."""
    if record is None or not record.complete or record.kickoff is None or record.last_complete_at is None:
        return False
    kickoff = record.kickoff
    if not kickoff + LATE_AFTER <= now <= kickoff + LATE_UNTIL:
        return False
    if record.last_complete_at >= kickoff + LATE_EARLY_WITHIN:
        return False  # 6시간 뒤에 받은 다 온 응답이 있다 (처음부터 늦게 받았거나 이미 다시 받음)
    late = [at for at in record.attempts_at if at >= kickoff + LATE_AFTER]
    if len(late) >= LATE_LIMIT:
        return False  # 늦은 시도가 실패·모자란 응답뿐이었다: 먼저 받은 통계로 둔다
    return not late or now - max(late) >= REFETCH_AFTER


# retry_state 결과 → 날짜 조회·ID를 아는 경기에서 건너뛴 이유 (지금까지와 같은 이름)
WANTED_SKIP = {"alreadyStored": "alreadyStored", "gaveUp": "incompleteGaveUp", "waiting": "incompleteWaiting"}


def stored_dates(today):
    """기본 실행이 읽는 날짜 폴더: 오늘부터 STORED_DAYS_BACK일 전까지."""
    return [today - timedelta(days=n) for n in range(STORED_DAYS_BACK + 1)]


def handler(event, context, *, fetch=http.get_json_with_headers, sleep=time.sleep, store=None, now=None, clock=None):
    """now: 이번 실행 시각(원본 키·다시 받기 판단). clock: 경기마다 받은 시각(fetchedAt). 테스트가 고정할 수 있다."""
    if clock is None:
        clock = (lambda: now) if now is not None else (lambda: datetime.now(timezone.utc))
    now = now or clock()
    dates, wanted, limit = parse_event(event, now.date())
    days, estimate_limit = parse_backfill(event)
    refetch = (event or {}).get("refetch", False)
    if not isinstance(refetch, bool):
        # 문자열 "false"가 참으로 읽혀 전체 원본을 읽고 다시 받기 규칙을 끄지 않게 (다른 event 값처럼 엄격히)
        raise ValueError("refetch must be true or false")
    headers = {af.KEY_HEADER: config.secret("APIFOOTBALL_KEY")}
    store = store or storage.from_env()
    # 하루 100회인 호출을 쓰기 전에 이번 실행의 저장 자리를 잡는다 (같은 분의 두 번째 실행은 여기서 멈춘다)
    with storage.reserve(store, [storage.raw_key(af.SOURCE, now)]):
        caller = af.Caller(fetch, sleep, headers, limit, Deadline(context))
        return _Run(caller, store, now, clock).collect(dates, wanted, refetch, days, estimate_limit)


class _Run:
    """한 번 실행의 상태: 받은 응답, 실패, 건너뜀, 백필 기록."""

    def __init__(self, caller, store, now, clock):
        self.caller, self.store, self.now, self.clock = caller, store, now, clock
        self.skipped = {"alreadyStored": [], "incompleteWaiting": [], "incompleteGaveUp": [], "notFinished": [],
                        "overLimit": [], "overQuota": [], "overTime": [], "afterStop": [], "notFound": [],
                        "dateQueryOverLimit": [], "dateQueryOverQuota": [], "dateQueryOverTime": [],
                        "dateQueryAfterStop": [], "estimateOther": [], "estimateMismatch": [], "estimateBroken": [],
                        "estimateWaiting": [], "estimateGaveUp": [], "lateIncomplete": [],
                        "lateNoXg": []}
        self.date_queries, self.failed_dates = {}, []
        self.fixtures, self.fetched_at, self.incomplete, self.failed = {}, {}, {}, []
        self.estimates, self.unsaved = {}, []
        self.refetched_late = []  # 킥오프 24시간 뒤 다시 받아 저장한 경기
        self.late_failed = []     # 킥오프 24시간 뒤 다시 받기 호출이 실패한 경기 (실행을 partial로)
        self.known = None
        self.stored_ids = None  # 백필 실행이면 저장된 두 원본에서 정체를 아는 경기 ID (날짜 조회만 남길지 정할 때)
        self.called = set()  # 이번 실행에서 부른 경기 ID

    def collect(self, dates, wanted, refetch, days, estimate_limit):
        # fixtureIds(옛 경기일 수 있음)·refetch는 드문 수동 실행이라 전체를 읽고 백필하지 않는다
        manual = bool(wanted) or refetch
        window = None if manual else stored_dates(self.now.date())
        bundles = af.load_bundles(self.store, af.SOURCE, window)
        records = af.records_of(bundles)
        backfilling = days > 0 and not manual
        if backfilling:
            # 저장된 두 원본(기간 폴더)에서 아는 경기. 이번 실행의 날짜 조회에 새 ID가 있는지도 이것으로 본다
            lineup_bundles = af.load_bundles(self.store, af.LINEUPS_SOURCE, window)
            known = backfill.known_fixtures([b for _, b in bundles + lineup_bundles])
            self.stored_ids = frozenset(known.ids)
        self.query_dates(dates, wanted)
        info, with_id, waiting = None, [], {}
        if backfilling:
            # 이번 실행의 날짜 조회도 더한다 (이번에 찾은 경기는 'ID를 아는 경기'라 추정하지 않는다)
            known.add_bundle({"dateQueries": self.date_queries})
            info, with_id, waiting = self.plan_backfill(days, window, records, wanted, known)
        late = self.fetch_wanted(wanted, records, refetch)
        if self.known is not None:
            # 이번 실행에서 받은 경기와 시도(받기·실패)도 더한다: 같은 실행에서 같은 ID를 두 번 부르지 않는다
            self.known.add_bundle({"fixtures": self.fixtures})
            records = self.records_now(bundles)
            self.report_known(info, with_id, records)
            waiting = self.check_blocks(info, waiting)
        if waiting:
            self.estimate(waiting, info, estimate_limit, records)
        # 늦은 재수집은 처음 받는 경기(날짜 조회·ID를 아는 경기·번호 추정) 뒤에 남은 호출로 (7-1 리뷰 L2: 세션 공백 뒤
        # 늦은 재수집 20건 안팎이 limit을 먼저 써서 놓친 경기 찾기가 밀렸다). 받은 시도 기록은 위에서 쓰지 않는다
        for fixture_id, had_xg in late:
            self.fetch_finished(fixture_id, late=True, had_xg=had_xg)
        if self.known is not None:
            self.check_expiring(info, days)
        return self.finish(info)

    def query_dates(self, dates, wanted):
        for d in dates:
            if self.caller.budget() <= 0:
                # 남은 호출이 없어 조회하지 못한 날짜도 결과에 남긴다 (collect_lineups와 같은 이름)
                self.skipped[self.caller.date_skip_reason()].append(d)
                continue
            what = f"date {d}"
            # 날짜 조회가 실패해도(API errors·HTTP·시간 초과·형식) 그 날짜만 실패로 남기고 다음 날짜로 간다
            try:
                body = self.caller.get(f"/fixtures?date={d}", what)
                with af.response_shape(what):
                    epl = [summarize(f) for f in body["response"] if f["league"]["id"] == af.EPL_LEAGUE_ID]
            except af.CALL_ERRORS as e:
                self.failed_dates.append(af.date_failure(d, e))
                continue
            self.date_queries[d] = epl
            wanted.extend(f["id"] for f in epl if f["status"] in af.FINISHED and f["id"] not in wanted)

    def fetch(self, fixture_id, inspect):
        """경기 ID 조회 1회. inspect(경기 또는 None)로 응답을 읽는다(모양이 다르면 그 경기만 실패).
        (응답, 경기, 받은 시각, inspect 결과) 또는 실패면 None (failed에 남긴다)."""
        what = f"fixture {fixture_id}"
        self.called.add(fixture_id)
        # 이 경기 호출이 실패해도(API errors·HTTP·시간 초과·형식) 그 경기만 실패로 남기고 다음 경기로 간다
        try:
            body = self.caller.get(f"/fixtures?id={fixture_id}", what)
            at = self.clock()  # 실행 시작이 아니라 이 경기를 받은 시각 (다시 받기 1시간 간격의 기준)
            with af.response_shape(what):
                fixture = af.fixture_of(body)
                outcome = inspect(fixture)
        except af.CALL_ERRORS as e:
            # 다시 받기 횟수·간격에 쓰도록 실패한 시각을 남긴다. 이 실패로 실행이 멈췄으면(stopped) 그 경기 시도로 세지 않는다
            self.failed.append(af.failure(fixture_id, e, self.clock(), stopped_run=self.caller.stopped is not None))
            return None
        return body, fixture, at, outcome

    def unsave(self, fixture_id, result, at, summary=None):
        """받았지만 저장하지 않은 응답을 시도로 남긴다 (묶음의 unsaved)."""
        self.unsaved.append(af.unsaved_entry(fixture_id, result, at, summary))

    def keep(self, fixture_id, body, fixture, at):
        self.fixtures[str(fixture_id)] = body
        self.fetched_at[str(fixture_id)] = at.isoformat()
        missing = af.missing_parts(fixture)
        if missing:
            self.incomplete[str(fixture_id)] = missing

    def fetch_wanted(self, wanted, records, refetch):
        """처음 받는 경기를 부른다. 킥오프 24시간 뒤 다시 받을 경기는 부르지 않고 [(ID, 앞 응답에 xG가 있었나)]로 돌려준다
        (collect가 번호 추정 뒤에 부른다)."""
        late = []
        for fixture_id in wanted:
            record = records.get(fixture_id)
            if not refetch and late_refetch_due(record, self.now):
                late.append((fixture_id, record.last_complete_has_xg))
                continue
            state = None if refetch else retry_state(record, self.now)
            if state is not None:
                self.skipped[WANTED_SKIP[state]].append(fixture_id)
                continue
            self.fetch_finished(fixture_id)
        return late

    def fetch_finished(self, fixture_id, late=False, had_xg=False):
        """끝난 경기 하나를 부른다. late: 킥오프 24시간 뒤 다시 받기(모자란 응답, had_xg인데 xG가 빠진 응답은 저장하지 않는다)."""
        if self.caller.budget() <= 0:
            self.skipped[self.caller.skip_reason()].append(fixture_id)
            return
        got = self.fetch(fixture_id, lambda f: None if f is None else (af.is_finished(f), af.summary(f)))
        if got is None:
            if late:
                self.late_failed.append(fixture_id)
            return
        body, fixture, at, outcome = got
        # 빈 응답·끝나지 않은 응답도 시도로 남긴다 (실행마다 같은 ID를 다시 부르지 않게, 1시간·3번)
        if fixture is None:
            self.skipped["notFound"].append(fixture_id)
            self.unsave(fixture_id, af.NOT_FOUND, at)
        elif not outcome[0]:
            self.skipped["notFinished"].append(fixture_id)
            self.unsave(fixture_id, af.NOT_FINISHED, at, outcome[1])
        elif late and af.missing_parts(fixture):
            # 먼저 받은 완전한 통계를 모자란 응답이 덮지 않게 저장하지 않는다 (시도로는 센다: 1시간 뒤 한 번 더)
            self.skipped["lateIncomplete"].append(fixture_id)
            self.unsave(fixture_id, af.LATE_INCOMPLETE, at, outcome[1])
        elif late and had_xg and not af.has_xg(fixture):
            # 먼저 받은 xG를 xG 없는 응답이 덮지 않게 저장하지 않는다 (시도로는 센다)
            self.skipped["lateNoXg"].append(fixture_id)
            self.unsave(fixture_id, af.LATE_NO_XG, at, outcome[1])
        else:
            self.keep(fixture_id, body, fixture, at)
            if late:
                self.refetched_late.append(fixture_id)

    def plan_backfill(self, days, window, records, wanted, known):
        """놓친 경기를 정하고, ID를 아는 경기는 wanted에 더한다. known은 저장된 두 원본 + 이번 실행의 날짜 조회.
        (백필 기록, ID를 아는 경기 [(Target, 경기 ID)], ID를 모르는 경기 {라운드: [Target]})."""
        info = {"days": days, "footballDataKey": None, "footballDataAgeHours": None, "targets": 0, "stored": [],
                "fetching": [], "estimateCalls": 0, "found": [], "missing": [], "problems": []}
        fd_key, payload, newer_season = backfill.latest_football_data(self.store, window)
        if newer_season is not None or self.now.date() > backfill.SEASON_LAST_DAY:
            # 시즌이 바뀌었다: SEASON·첫 경기 ID·팀 대응을 고치기 전에는 놓친 경기를 바르게 찾을 수 없다(조용히 꺼지지 않게 실패)
            info["skipped"] = "seasonChanged"
            info["problems"].append({"reason": "seasonChanged", "season": backfill.SEASON, "newerSeason": newer_season,
                                     "lastDay": backfill.SEASON_LAST_DAY.isoformat()})
            log.error("collect-match-stats backfill: season %d is over (newer football-data season %s, last day %s); "
                      "update SEASON, SEASON_FIRST_FIXTURE_ID and common/teams.py", backfill.SEASON, newer_season,
                      backfill.SEASON_LAST_DAY)
            return info, [], {}
        if fd_key is None:
            # football-data를 기간 안에 한 번도 받지 않았다: 놓친 경기를 알 수 없다. 백필이 꺼진 채 정상처럼 보이지 않게 실패
            info["skipped"] = "noFootballData"
            info["problems"].append({"reason": "noFootballData"})
            log.warning("collect-match-stats backfill skipped: no %s %d raw in the last %d days; run "
                        "collect_football_data first", backfill.FOOTBALL_DATA_SOURCE, backfill.SEASON, STORED_DAYS_BACK)
            return info, [], {}
        age = self.now - storage.key_time(fd_key)
        info["footballDataKey"], info["footballDataAgeHours"] = fd_key, round(age.total_seconds() / 3600, 1)
        if age > backfill.STALE_AFTER:
            log.warning("collect-match-stats backfill uses %s, %.1f hours old; run collect_football_data first",
                        fd_key, info["footballDataAgeHours"])
        try:
            found, unknown = backfill.targets(payload, self.now, days)
        except backfill.BackfillError as e:
            info["problems"].append({"reason": "badFootballData", "error": str(e)[:af.MAX_ERROR_LENGTH]})
            return info, [], {}
        info["problems"].extend({"reason": "unknownTeam", "match": m} for m in unknown)
        info["targets"] = len(found)
        self.known = known
        with_id, waiting = backfill.split(found, self.known)
        for _, fixture_id in with_id:
            record = records.get(fixture_id)
            if record is not None and record.complete:
                info["stored"].append(fixture_id)
                # 세션이 꺼져 있어 날짜 조회 범위(어제·오늘)를 지난 경기도 킥오프 24시간 뒤 다시 받기를 한다
                if late_refetch_due(record, self.now) and fixture_id not in wanted:
                    wanted.append(fixture_id)
            elif fixture_id not in wanted:
                wanted.append(fixture_id)
        return info, with_id, waiting

    def report_known(self, info, with_id, records):
        """ID를 아는 백필 대상: 이번 실행에서 실제로 부른 경기(fetching)와, 저장된 응답이 하나도 없는 대상의 이유(missing).
        records는 이번 실행의 시도를 포함한다."""
        for target, fixture_id in with_id:
            if fixture_id in self.called:
                info["fetching"].append(fixture_id)
            record = records.get(fixture_id)
            if record is not None and record.saved:
                continue  # 저장된 응답이 있다 (모자라면 다시 받기 규칙을 따른다, 3번이면 incompleteGaveUp으로 success)
            # 저장된 응답 없이 3번 시도했으면 fetchGaveUp(실행 failed, probeGaveUp과 같다)
            info["missing"].append(missing_entry(target, self.known_reason(fixture_id, record), [fixture_id]))

    def known_reason(self, fixture_id, record):
        """ID를 아는 대상에 저장된 응답이 없는 이유."""
        state = retry_state(record, self.now)
        if state == "gaveUp":
            return "fetchGaveUp"
        if fixture_id in self.called:
            if any(f["id"] == fixture_id for f in self.failed):
                return "fetchFailed"
            return "notFound" if fixture_id in self.skipped["notFound"] else "notFinished"
        if state == "waiting":
            return "fetchWaiting"
        return next((r for r in ("afterStop", "overLimit", "overQuota", "overTime") if fixture_id in self.skipped[r]),
                    "notCalled")

    def check_blocks(self, info, waiting):
        """번호 추정 전에 저장된 경기가 자기 라운드 블록 안에 있는지 본다. 밖에 있으면 추정하지 않는다.
        (추정할 ID를 모르는 경기 {라운드: [Target]}, 추정하지 않으면 {})."""
        outside = backfill.outside_blocks(self.known)
        if outside:
            info["outsideBlocks"] = outside
            log.warning("collect-match-stats: stored fixtures %s are outside their round's ID block", outside)
        if outside and waiting:
            # 번호 규칙이 깨졌다: 추정하지 않는다 (ID를 아는 경기 백필은 그대로)
            info["problems"].append({"reason": "estimateDisabled", "fixtures": outside})
            for targets in waiting.values():
                info["missing"].extend(t.describe("estimateDisabled") for t in targets)
            return {}
        return waiting

    def estimate(self, waiting, info, limit, records):
        """번호 추정: 라운드 블록에서 정체를 모르는 ID를 오름차순으로 불러 확인한다. 킥오프가 가장 이른 대상의 라운드부터.
        추정 ID도 다시 받기 규칙(retry_state)을 따른다: 호출 실패·빈 응답·번호 규칙이 깨진 응답도 시도로 세어, 마지막 시도
        뒤 1시간이 지나야 다시 부르고, 3번이면 더 부르지 않는다. 기다리거나 포기한 ID는 부르지 않고 추정 호출 수에도
        세지 않은 채 다음 후보로 간다. 단 번호 규칙이 깨졌던 ID를 아직 다시 볼 수 없으면 그 자리에서 추정을 멈춘다."""
        stop = None  # 남은 라운드 전부를 멈춘 이유
        for round_ in backfill.round_order(waiting):
            pending, probe_failed, waited, gave_up = list(waiting[round_]), False, False, []
            first = self.mismatched_first(pending, info, records)
            for fixture_id in first + backfill.candidates(round_, self.known):
                if not pending or stop:
                    break
                record = records.get(fixture_id)
                state = retry_state(record, self.now)
                if state is not None and af.ESTIMATE_BROKEN in record.results:
                    # 리그·시즌·라운드가 달랐던 ID(번호 규칙이 깨짐)를 아직 다시 볼 수 없다: 부르지 않고 이번에도 멈춘다
                    info["problems"].append({"reason": "estimateBroken", "fixture": fixture_id, "seenBefore": True})
                    stop = "estimateBroken"
                    break
                if state == "waiting":
                    self.skipped["estimateWaiting"].append(fixture_id)
                    waited = True
                    continue
                if state == "gaveUp":
                    self.skipped["estimateGaveUp"].append(fixture_id)
                    gave_up.append(fixture_id)
                    continue
                if info["estimateCalls"] >= limit:
                    stop = "estimateOverLimit"
                    break
                if self.caller.budget() <= 0:
                    stop = self.caller.skip_reason()
                    break
                info["estimateCalls"] += 1
                got = self.fetch(fixture_id, lambda f, r=round_, p=tuple(pending): None if f is None else (
                    backfill.check(f, r, p), backfill.estimate_summary(f)))
                if got is None:
                    probe_failed = True
                    continue
                body, fixture, at, outcome = got
                if outcome is None:
                    self.skipped["notFound"].append(fixture_id)
                    self.unsave(fixture_id, af.NOT_FOUND, at)
                    continue
                (result, target), summary = outcome
                if result == "mismatch":
                    # 두 팀은 맞는데 킥오프가 24시간 밖: 확인을 통과하지 못했으므로 estimates('아는 경기')에 넣지 않는다.
                    # 시도로만 남겨 1시간 뒤 같은 확인을 다시 하고, 3번이면 포기한다(estimateMismatchGaveUp)
                    pending.remove(target)
                    self.skipped["estimateMismatch"].append(fixture_id)
                    self.unsave(fixture_id, af.ESTIMATE_MISMATCH, at, summary)
                    info["problems"].append({"reason": "estimateMismatch", "fixture": fixture_id,
                                             "match": target.match_id})
                    info["missing"].append(target.describe("estimateMismatch"))
                    continue
                if result == "broken":
                    # 리그·시즌·라운드가 다르다: 번호 규칙이 깨졌으므로 저장하지 않고 남은 추정을 모두 멈춘다.
                    # 시도로 남겨 다음 실행이 1시간 안에 다시 부르지 않게 한다(그동안은 부르지 않고 멈춘다)
                    self.skipped["estimateBroken"].append(fixture_id)
                    self.unsave(fixture_id, af.ESTIMATE_BROKEN, at, summary)
                    info["problems"].append({"reason": "estimateBroken", "fixture": fixture_id})
                    stop = "estimateBroken"
                    break
                self.estimates[str(fixture_id)] = summary  # 다음 실행이 같은 ID를 다시 부르지 않게
                if result == "other":
                    self.skipped["estimateOther"].append(fixture_id)
                    continue
                pending.remove(target)
                if result == "notFinished":
                    # ID는 찾았지만 저장할 응답은 없다 (다음 실행이 그 ID로 부른다, 1시간 뒤)
                    self.skipped["notFinished"].append(fixture_id)
                    self.unsave(fixture_id, af.NOT_FINISHED, at, summary)
                    info["found"].append(fixture_id)
                    info["missing"].append(target.describe("notFinished"))
                else:
                    self.keep(fixture_id, body, fixture, at)
                    info["found"].append(fixture_id)
            if pending:
                # 블록을 다 봤는데 못 찾음: 3번 실패해 포기한 ID가 있으면 probeGaveUp(실패), 이번에 호출이 실패했으면
                # probeFailed, 1시간을 기다리는 ID가 있으면 probeWaiting(다음 실행이 이어 본다), 아니면 번호 규칙 밖이다
                reason = stop or ("probeGaveUp" if gave_up else "probeFailed" if probe_failed
                                  else "probeWaiting" if waited else "notInBlock")
                # probeGaveUp의 ID는 추정 후보일 뿐이다: 수동으로 받기 전에 그 경기인지 확인한다(README)
                info["missing"].extend(missing_entry(t, reason, gave_up if reason == "probeGaveUp" else ())
                                       for t in pending)

    def check_expiring(self, info, days):
        """백필 창 끝까지 24시간이 안 남은 대상을 이번 실행에서 받지 못했으면(이유와 관계없이) 실패로 드러낸다.
        estimateOverLimit·overLimit처럼 '다음 실행이 이어 받는' 이유여도 다음 실행 때는 창 밖이라 조용히 빠지기 때문이다."""
        edge = self.now - timedelta(days=days) + backfill.EXPIRES_WITHIN
        for m in info["missing"]:
            if datetime.fromisoformat(m["kickoff"]) < edge:
                info["problems"].append({"reason": "expiresSoon", "match": m["match"], "missing": m["reason"]})

    def mismatched_first(self, pending, info, records):
        """두 팀은 맞고 킥오프만 달랐던 추정 ID가 있는 대상: 블록을 다시 훑지 않고 그 ID만 본다.
        다시 부를 수 있으면 먼저 부를 ID 목록에 넣고, 1시간 전이면 estimateMismatchWaiting, 3번이면 estimateMismatchGaveUp으로
        missing에 넣고 pending에서 뺀다."""
        first = []
        for target in list(pending):
            fixture_id = self.known.mismatched.get(target.pair)
            if fixture_id is None:
                continue
            state = retry_state(records.get(fixture_id), self.now)
            if state not in ("waiting", "gaveUp"):
                first.append(fixture_id)
                continue
            pending.remove(target)
            self.skipped["estimateWaiting" if state == "waiting" else "estimateGaveUp"].append(fixture_id)
            info["missing"].append(missing_entry(
                target, "estimateMismatchWaiting" if state == "waiting" else "estimateMismatchGaveUp", [fixture_id]))
        return first

    def records_now(self, bundles):
        """저장된 묶음과 이번 실행에서 지금까지 한 시도를 합친 경기별 시도 상태."""
        return af.records_of(bundles + [(storage.raw_key(af.SOURCE, self.now), self.payload())])

    def payload(self, status=None, info=None):
        """이번 실행의 원본 묶음 (모양은 common/api_football.py 맨 위). 저장할 때와 시도 기록을 다시 셀 때 같이 쓴다."""
        payload = {"fixtures": self.fixtures, "fetchedAt": self.fetched_at, "incomplete": self.incomplete,
                   "dateQueries": self.date_queries,
                   "run": af.run_info(COLLECTOR, status, self.caller, self.failed, self.failed_dates, self.skipped)}
        if status == "partial":
            payload["run"]["problem"] = self.partial_problem()
        if self.estimates:
            payload["estimates"] = self.estimates
        if self.unsaved:
            payload["unsaved"] = self.unsaved
        if self.refetched_late:
            payload["refetchedLate"] = self.refetched_late
        if info is not None:
            payload["backfill"] = info
        return payload

    def new_date_query_ids(self):
        """이번 실행의 날짜 조회에서 저장된 두 원본(기간 폴더)에 없던 경기 ID. 백필하지 않는 실행이면 빈 집합."""
        if self.stored_ids is None:
            return set()
        return {s["id"] for rows in self.date_queries.values() for s in rows} - self.stored_ids

    def partial_problem(self):
        return f"late re-fetch failed: {sorted(set(self.late_failed))} (complete stats already stored)"

    def finish(self, info):
        # 늦은 재수집 호출의 실패만으로는 failed가 아니다: 그 경기는 이미 다 온 통계가 있다
        late = set(self.late_failed)
        others = [f for f in self.failed if f.get("id") not in late]
        status = af.run_status(others + self.failed_dates, self.caller.stopped, self.skipped)
        if status == "success" and late:
            status = "partial"
        if info is not None and (info["problems"] or any(m["reason"] in FAILING_MISSING for m in info["missing"])):
            status = "failed"
        skipped = {k: v for k, v in self.skipped.items() if v}
        key = None
        # 실패한 실행은 받은 것이 없어도 run을 남긴다 (적재 쪽이 실패를 기록할 수 있게).
        # 추정으로 알게 된 경기(estimates)나 저장하지 않은 응답의 시도(unsaved)만 있어도 남긴다
        # (다음 실행이 같은 ID를 다시 부르지 않게). 백필 실행은 날짜 조회에 저장소에 없던 경기 ID가 있어도 남긴다
        # (며칠 뒤 백필이 그 ID를 안다. load-to-rds는 0행 success로 적재한다)
        # partial(늦은 재수집 실패)도 남긴다: 그 실패를 늦은 시도로 세야 1시간 간격·2번 상한이 걸린다
        if (self.fixtures or self.estimates or self.unsaved or self.new_date_query_ids()
                or status in ("failed", "partial")):
            key = storage.save_raw(self.store, af.SOURCE, self.payload(status, info), self.now)
        result = {"collector": COLLECTOR, "status": status, "key": key,
                  "calls": self.caller.calls, "quota": self.caller.quota, "saved": sorted(int(i) for i in self.fixtures),
                  "incomplete": {int(k): v for k, v in self.incomplete.items()}, "failed": self.failed,
                  "failedDates": self.failed_dates, "stoppedBy": self.caller.stopped, "skipped": skipped,
                  "refetchedLate": self.refetched_late, "dateQueries": self.date_queries, "backfill": info}
        log.info("collect-match-stats: %d call(s), saved %s (late re-fetch %s), skipped %s, quota %s",
                 self.caller.calls, result["saved"], self.refetched_late, skipped, self.caller.quota)
        if info is not None and (info["missing"] or info["problems"]):
            log.warning("collect-match-stats backfill: missing %s, problems %s", info["missing"], info["problems"])
            for m in info["missing"]:
                if "recover" in m:
                    log.warning("collect-match-stats gave up on match %s (%s); after checking the fixture ID, run "
                                "collect_match_stats %s", m["match"], m["reason"], m["recover"])
        if status == "failed":
            log.error("collect-match-stats failed for %s, dates %s (stopped by %s, over time %s, backfill problems "
                      "%s); saved what was fetched to %s", self.failed, self.failed_dates, self.caller.stopped,
                      self.skipped["overTime"] + self.skipped["dateQueryOverTime"],
                      info["problems"] if info else None, key)
        elif status == "partial":
            log.warning("collect-match-stats partial: %s; saved to %s", self.partial_problem(), key)
        return result
