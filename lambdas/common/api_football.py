"""API-Football 공통: 호출 설정과 원본 묶음 형식 (collect_match_stats, collect_lineups, 수동 원본 가져오기, load_to_rds).

무료 플랜(11-08 확인): 하루 100회(UTC 00:00 초기화), season=·ids= 조회 막힘, 날짜 조회는 UTC 어제·오늘·내일만,
경기 ID 조회(/fixtures?id=)는 지난 경기도 된다. 경기 ID 조회 한 번에 경기 정보·통계·라인업이 모두 들어 있다.
킥오프 전에는 lineups가 []이다가 발표되면 경기 후와 같은 모양(formation, startXI의 pos·grid)으로 온다(11-09 확인:
킥오프 54분 전 [], 15분 전 두 팀 11명씩). 날짜 조회 응답에는 lineups가 없다.

원본 묶음 api-football-fixtures (collect_match_stats, 끝난 경기):
    {"fixtures": {"<경기 ID>": <GET /fixtures?id= 응답 전체: {"get", "parameters", "errors", "results", "response": [...]}>},
     "fetchedAt": {"<경기 ID>": ISO 시각},                                       그 경기를 받은 시각
     "incomplete": {"<경기 ID>": ["statistics" | "lineups"]},                    (수집 함수만, 모자란 응답)
     "dateQueries": {"YYYY-MM-DD": [EPL 경기 {id, status, kickoff, home, away}]}, (수집 함수만, 찾는 데 쓴 요약)
     "unsaved": [{"id", "result", "at", 경기 요약}],                              (수집 함수만, 있을 때만)
                받았지만 저장하지 않은 응답: result = notFinished | notFound | estimateBroken | estimateMismatch |
                lateIncomplete(킥오프 24시간 뒤 다시 받은 응답이 모자람) | lateNoXg(그 응답에 앞에 있던 xG가 없음).
                받기·호출 실패와 함께 다시 받기 시도로 센다
     "refetchedLate": [경기 ID],                                                  (수집 함수만, 있을 때만)
                킥오프 24시간 뒤 다시 받아 저장한 경기 (xG 사후 수정 대응, collect_match_stats의 late_refetch_due)
     "estimates": {"<경기 ID>": 요약 + round}, "backfill": {...}                  (수집 함수만, 7일 백필의 기록)
     "run": {...},                                                               (수집 함수만, 아래)
     "importedFrom": "..."}                                                      (수동 원본 가져오기만)

원본 묶음 api-football-lineups (collect_lineups, 킥오프 전 공식 선발):
    {"fixtures": {...}, "fetchedAt": {...}                  위와 같은 모양. 두 팀 선발 11명씩이 다 있는 경기만
     "dateQueries": {...}, "dateQueriedAt": {"YYYY-MM-DD": ISO 시각}     이번 실행에서 새로 부른 날짜 조회만
     "fixtureUpdates": {"<경기 ID>": {id, status, kickoff, home, away, at}},
                                       경기 ID 응답이 날짜 조회와 달랐던 경기(연기·킥오프 변경)의 최신 상태
     "run": {...}}

run (두 묶음 공통, run_info): 이 묶음을 만든 실행의 결과. 적재 쪽이 collection_runs에 실패를 남길 때 쓴다.
    {"collector": "collect-match-stats", "status": "success" | "partial" | "failed", "calls": 호출 수,
     (partial: collect-match-stats의 늦은 재수집 호출만 실패. 그때 "problem": 한 줄 이유가 붙는다)
     "quota": {dayLimit, dayRemaining, minuteLimit, minuteRemaining} (없으면 null),
     "failed": [{"id": 경기 ID, "error": 이유, "at": ISO 시각}],  경기별 호출 실패. 그 실패로 실행 전체가 멈췄으면
                                                              "stoppedRun": true도 붙는다(그 경기 탓이 아니라 시도로 세지 않음)
     "failedDates": [{"date": "YYYY-MM-DD", "error": 이유}],  날짜 조회 실패
     "stoppedBy": 남은 호출을 멈춘 오류 | null,
     "skipped": {이유: [경기 ID 또는 날짜]}}                  비어 있지 않은 이유만 (overLimit·overQuota·overTime·afterStop·
                                                              dateQueryOver*·alreadyStored 등, 결과의 skipped와 같다)
    받은 것이 없어도 status가 failed면 run만 담은 묶음(fixtures {})을 저장한다 (README '실패 기록').
"""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone

from common import http, storage

BASE_URL = "https://v3.football.api-sports.io"
KEY_HEADER = "x-apisports-key"
EPL_LEAGUE_ID = 39
NOT_STARTED = "NS"
FINISHED = frozenset({"FT", "AET", "PEN"})
# 시작했거나 끝난 상태. 이 밖의 NS가 아닌 상태(TBD·PST·CANC)는 일정 미정·연기·취소
STARTED = FINISHED | frozenset({"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE", "ABD", "AWD", "WO"})
STARTERS = 11
SOURCE = "api-football-fixtures"
LINEUPS_SOURCE = "api-football-lineups"
# 무료 플랜 분당 호출 제한을 넘지 않게 (football-data와 같은 간격)
MIN_INTERVAL_SECONDS = 6.5
# 응답 헤더의 남은 호출 수 (11-09 실제 응답으로 이름 확인: 하루 100, 분당 10)
QUOTA_HEADERS = {"dayLimit": "x-ratelimit-requests-limit", "dayRemaining": "x-ratelimit-requests-remaining",
                 "minuteLimit": "x-ratelimit-limit", "minuteRemaining": "x-ratelimit-remaining"}
# 다음 호출도 실패할 오류 (남은 호출을 멈춘다): errors의 키 하루 한도(requests)·키(token)·분당 한도(rateLimit)·
# 접근(access), HTTP 401·403·429. 그 밖의 오류(plan 등 요청별 오류, 5xx, 시간 초과, 형식 오류)는 그 경기만 실패
FATAL_ERROR_KEYS = frozenset({"requests", "token", "rateLimit", "access"})
FATAL_HTTP_STATUSES = frozenset({401, 403, 429})
MAX_ERROR_LENGTH = 300


class ApiFootballError(Exception):

    def __init__(self, message, fatal=False):
        super().__init__(message)
        self.fatal = fatal


# 수집 함수가 '그 경기만 실패'로 기록하는 호출 오류
CALL_ERRORS = (http.FetchError, ApiFootballError)


def url(path):
    return BASE_URL + path


def quota_of(headers):
    """응답 헤더 → {dayLimit, dayRemaining, minuteLimit, minuteRemaining} (없으면 None)."""
    quota = {}
    for name, header in QUOTA_HEADERS.items():
        value = str((headers or {}).get(header, "")).strip()
        quota[name] = int(value) if value.isdigit() else None
    return quota


class Caller:
    """수집 함수의 API-Football 호출: 호출 간격, 호출 수, 남은 하루 호출 수에 따른 상한, 멈춰야 할 오류.

    fetch(url, headers)는 (JSON, 응답 헤더)를 돌려준다(http.get_json_with_headers). 남은 하루 호출 수는 응답마다
    헤더로 갱신하고, 그 수가 이번 실행의 limit보다 적으면 그만큼만 쓴다(첫 응답 전에는 모른다).
    다음 호출도 실패할 오류(FATAL_*)가 나면 stopped에 이유를 남기고 그 뒤로는 budget이 0이다.
    deadline(common.deadline.Deadline)이 다음 호출 뒤 저장할 시간이 없다고 하면 budget이 0이다(overTime).
    """

    def __init__(self, fetch, sleep, headers, limit, deadline=None):
        self.fetch, self.sleep, self.headers, self.limit = fetch, sleep, headers, limit
        self.deadline = deadline
        self.calls = 0
        self.quota = quota_of({})
        self.stopped = None

    def _interval(self):
        return MIN_INTERVAL_SECONDS if self.calls > 0 else 0

    def budget(self):
        """이번 실행에서 더 부를 수 있는 호출 수."""
        if self.stopped:
            return 0
        left = self.limit - self.calls
        if self.quota["dayRemaining"] is not None:
            left = min(left, self.quota["dayRemaining"])
        if left > 0 and self.deadline is not None and not self.deadline.allows(self._interval()):
            return 0
        return max(left, 0)

    def skip_reason(self):
        """budget이 0일 때 남은 경기를 건너뛰는 이유: afterStop / overLimit / overQuota / overTime."""
        if self.stopped:
            return "afterStop"
        if self.calls >= self.limit:
            return "overLimit"
        if self.quota["dayRemaining"] is not None and self.quota["dayRemaining"] <= 0:
            return "overQuota"
        return "overTime"

    def date_skip_reason(self):
        """budget이 0이라 건너뛴 날짜 조회의 이유: dateQueryOverLimit·OverQuota·OverTime·AfterStop."""
        reason = self.skip_reason()
        return "dateQuery" + reason[0].upper() + reason[1:]

    def get(self, path, what):
        if self.calls > 0:
            self.sleep(MIN_INTERVAL_SECONDS)
        self.calls += 1
        try:
            body, response_headers = self.fetch(url(path), self.headers)
        except http.HttpError as e:
            if e.status in FATAL_HTTP_STATUSES:
                self.stopped = f"{what}: HTTP {e.status}"
            raise
        latest = quota_of(response_headers)
        self.quota = {k: v if v is not None else self.quota[k] for k, v in latest.items()}
        try:
            return check(body, what)
        except ApiFootballError as e:
            if e.fatal:
                self.stopped = str(e)[:MAX_ERROR_LENGTH]
            raise


# collect_match_stats 7일 백필에서 찾지 못한 경기의 이유 중 실행을 failed로 만드는 것 (번호 규칙이 깨짐, 시간 부족, 3번 포기).
# 묶음의 backfill.missing에 남고, load-to-rds가 collection_runs의 실패 이유를 쓸 때도 이것을 본다
BACKFILL_FAILING_MISSING = frozenset({"notInBlock", "estimateBroken", "estimateDisabled", "overTime", "probeGaveUp",
                                      "estimateMismatchGaveUp", "fetchGaveUp"})


def is_over_time(reason):
    """skipped의 이유 이름이 시간 부족(overTime, dateQueryOverTime)인가."""
    return reason == "overTime" or reason.endswith("OverTime")


def run_status(failed, stopped, skipped):
    """수집 결과의 status. 실패한 호출·멈춤·시간 부족으로 못 한 일이 있으면 failed.
    overLimit·overQuota는 정해 둔 상한이라 실패가 아니다(다음 실행이 이어 받는다). 시간 부족은 Lambda 제한 시간이
    이번 일에 모자란다는 뜻이라(설정 문제일 수 있어) 실패로 드러낸다."""
    if failed or stopped or any(ids and is_over_time(reason) for reason, ids in skipped.items()):
        return "failed"
    return "success"


def run_info(collector, status, caller, failed, failed_dates, skipped):
    """원본 묶음의 run 필드 (모양은 이 모듈 맨 위 설명)."""
    return {"collector": collector, "status": status, "calls": caller.calls, "quota": caller.quota,
            "failed": failed, "failedDates": failed_dates, "stoppedBy": caller.stopped,
            "skipped": {k: v for k, v in skipped.items() if v}}


def check(body, what):
    """API-Football은 플랜 제한·잘못된 요청도 HTTP 200에 errors로 알려준다."""
    if not isinstance(body, dict) or "response" not in body:
        raise ApiFootballError(f"{what}: unexpected body")
    errors = body.get("errors")
    if errors:
        raise ApiFootballError(f"{what}: {errors}", fatal=_is_fatal(errors))
    return body


def _is_fatal(errors):
    if isinstance(errors, dict):
        keys = set(errors)
    elif isinstance(errors, list):
        keys = {k for e in errors if isinstance(e, dict) for k in e}
    else:
        keys = set()
    return bool(keys & FATAL_ERROR_KEYS)


@contextmanager
def response_shape(what):
    """응답을 읽다가 필드가 없거나 모양이 다르면 그 경기만 실패하도록 ApiFootballError로 바꾼다."""
    try:
        yield
    except (KeyError, TypeError, IndexError, AttributeError, ValueError) as e:
        raise ApiFootballError(f"{what}: unexpected response shape ({type(e).__name__}: {e})") from None


def failure(fixture_id, error, at=None, stopped_run=False):
    """경기별 호출 실패 기록. at은 실패한 시각, stopped_run은 이 실패(하루 한도·키 오류 등)로 실행 전체가 멈췄는지."""
    entry = {"id": fixture_id, "error": str(error)[:MAX_ERROR_LENGTH]}
    if at is not None:
        entry["at"] = at.isoformat()
    if stopped_run:
        entry["stoppedRun"] = True
    return entry


def date_failure(day, error):
    return {"date": day, "error": str(error)[:MAX_ERROR_LENGTH]}


def fixture_of(envelope):
    """경기 ID 조회 응답의 경기 하나. 없으면 None."""
    response = envelope.get("response") or []
    return response[0] if response else None


def is_finished(fixture):
    return fixture["fixture"]["status"]["short"] in FINISHED


def kickoff_of(fixture):
    return datetime.fromisoformat(fixture["fixture"]["date"])


def summary(fixture):
    """날짜 조회·경기 ID 응답의 경기 요약 (원본 묶음의 dateQueries·fixtureUpdates)."""
    return {"id": fixture["fixture"]["id"], "status": fixture["fixture"]["status"]["short"],
            "kickoff": fixture["fixture"]["date"], "home": fixture["teams"]["home"]["id"],
            "away": fixture["teams"]["away"]["id"]}


def lineup_state(fixture):
    """'complete'(두 팀 모두 선발 11명) / 'empty'(아직 없음) / 'partial'(한 팀만이거나 선발이 모자람)."""
    lineups = fixture.get("lineups") or []
    if not lineups:
        return "empty"
    teams = {fixture["teams"]["home"]["id"], fixture["teams"]["away"]["id"]}
    by_team = {lu["team"]["id"]: lu for lu in lineups}
    if set(by_team) != teams or any(len(lu.get("startXI") or []) != STARTERS for lu in by_team.values()):
        return "partial"
    return "complete"


def missing_parts(fixture):
    """끝난 경기 응답에서 빠진 것: 'statistics'(두 팀 통계), 'lineups'(두 팀 선발 11명씩). 다 있으면 []."""
    try:
        teams = {fixture["teams"]["home"]["id"], fixture["teams"]["away"]["id"]}
        stats = {s["team"]["id"]: s.get("statistics") for s in fixture.get("statistics") or []}
        missing = []
        if set(stats) != teams or not all(isinstance(v, list) and v for v in stats.values()):
            missing.append("statistics")
        if lineup_state(fixture) != "complete":
            missing.append("lineups")
        return missing
    except (KeyError, TypeError, AttributeError):
        return ["statistics", "lineups"]


# 시도 결과 종류 (StoredFixture.results)
SAVED = "saved"      # 응답을 받아 저장했다 (모자란 응답 포함)
FAILED = "failed"    # 호출이 실패했다 (run.failed, 실행을 멈춘 실패는 빼고)
# 응답은 받았지만 저장하지 않은 시도 (묶음의 unsaved). 이것도 다시 받기 규칙(1시간·3번)에 센다
NOT_FINISHED = "notFinished"            # 아직 끝나지 않은 경기
NOT_FOUND = "notFound"                  # 빈 응답 (그 ID의 경기가 없음)
ESTIMATE_BROKEN = "estimateBroken"      # 추정 ID의 리그·시즌·라운드가 다름 (번호 규칙이 깨짐)
ESTIMATE_MISMATCH = "estimateMismatch"  # 추정 ID의 두 팀은 맞는데 킥오프가 football-data와 다름
# 킥오프 24시간 뒤 다시 받은 응답이 모자람: 먼저 받은 완전한 통계를 덮지 않게 저장하지 않는다 (collect_match_stats)
LATE_INCOMPLETE = "lateIncomplete"
# 킥오프 24시간 뒤 다시 받은 응답에 앞에 받은 xG가 없음: 먼저 받은 xG를 지우지 않게 저장하지 않는다 (7-1 리뷰 L1)
LATE_NO_XG = "lateNoXg"
UNSAVED_RESULTS = frozenset({NOT_FINISHED, NOT_FOUND, ESTIMATE_BROKEN, ESTIMATE_MISMATCH, LATE_INCOMPLETE, LATE_NO_XG})


def unsaved_entry(fixture_id, result, at, summary=None):
    """묶음의 unsaved 항목: 받았지만 저장하지 않은 응답 (경기 요약이 있으면 함께)."""
    return {**(summary or {}), "id": fixture_id, "result": result, "at": at.isoformat()}


@dataclass(frozen=True)
class StoredFixture:
    complete: bool       # 다 온 응답이 하나라도 저장돼 있다
    attempts: int        # 시도 횟수: 저장된 응답(모자란 응답 포함) + 경기별 호출 실패(run.failed, 실행을 멈춘 실패는 빼고)
                         # + 받았지만 저장하지 않은 응답(unsaved)
    last_at: datetime    # 마지막으로 시도한 시각 (받은 시각 또는 실패한 시각)
    saved: bool = False  # 저장된 응답(모자란 응답 포함)이 하나라도 있다
    results: frozenset = frozenset()  # 시도 결과 종류들 (SAVED, FAILED, ...)
    kickoff: datetime | None = None           # 시도에 남은 킥오프 (저장된 응답·저장하지 않은 응답의 요약, 나중 것이 먼저)
    last_complete_at: datetime | None = None  # 다 온 응답을 마지막으로 받은 시각
    attempts_at: tuple = ()                   # 모든 시도 시각, 오래된 것부터 (len == attempts)
    last_complete_has_xg: bool = False        # 마지막으로 받은 다 온 응답에 두 팀 xG가 있었다 (has_xg)


@dataclass(frozen=True)
class Attempt:
    """묶음에 남은 시도 한 건."""
    fixture_id: int
    result: str
    complete: bool
    at: datetime
    kickoff: datetime | None = None
    has_xg: bool = False


def has_xg(fixture):
    """두 팀 통계에 모두 xG(type expected_goals, 값이 비어 있지 않음)가 있는가. 모양이 다르면 False."""
    try:
        teams = {fixture["teams"]["home"]["id"], fixture["teams"]["away"]["id"]}
        with_xg = {s["team"]["id"] for s in fixture.get("statistics") or []
                   if any(isinstance(v, dict) and v.get("type") == "expected_goals" and v.get("value") not in (None, "")
                          for v in s.get("statistics") or [])}
    except (KeyError, TypeError, AttributeError):
        return False
    return teams <= with_xg


def _kickoff_or_none(fixture):
    try:
        at = kickoff_of(fixture)
    except (KeyError, TypeError, ValueError):
        return None
    return at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)


def _time_or(value, default):
    """ISO 시각. 없거나 형식이 다르면 default, 시간대가 없으면 UTC로 본다."""
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return default
    return at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)


def _attempts_in(bundle, saved_at):
    """묶음 하나의 시도 (Attempt)."""
    fetched = bundle.get("fetchedAt") or {}
    for fixture_id, envelope in (bundle.get("fixtures") or {}).items():
        fixture = fixture_of(envelope)
        yield Attempt(int(fixture_id), SAVED, fixture is not None and not missing_parts(fixture),
                      _time_or(fetched.get(fixture_id), saved_at),
                      None if fixture is None else _kickoff_or_none(fixture),
                      fixture is not None and has_xg(fixture))
    for failed in (bundle.get("run") or {}).get("failed") or []:
        if not isinstance(failed, dict) or failed.get("stoppedRun"):
            continue
        try:
            fixture_id = int(failed["id"])
        except (KeyError, TypeError, ValueError):
            continue
        yield Attempt(fixture_id, FAILED, False, _time_or(failed.get("at"), saved_at))
    for entry in bundle.get("unsaved") or []:
        if not isinstance(entry, dict) or entry.get("result") not in UNSAVED_RESULTS:
            continue
        try:
            fixture_id = int(entry["id"])
        except (KeyError, TypeError, ValueError):
            continue
        yield Attempt(fixture_id, entry["result"], False, _time_or(entry.get("at"), saved_at),
                      _time_or(entry.get("kickoff"), None))


def stored_fixtures(store, source=SOURCE, dates=None):
    """저장소의 원본 묶음에서 경기별 시도 상태. 다 왔는지는 저장된 응답 내용으로 다시 계산한다(표시가 없는 예전 묶음도).
    경기별 호출 실패도 시도로 세어 다시 받기 상한·간격을 똑같이 적용한다(하루 한도·키 오류로 실행이 멈춘 실패는 빼고).
    dates를 주면 그 날짜 폴더의 원본만 읽는다(S3 전체 목록·전체 원본을 매번 읽지 않게)."""
    return records_of(load_bundles(store, source, dates))


def load_bundles(store, source, dates=None):
    """[(키, 묶음)], 오래된 것부터. 한 번 읽어 시도 기록과 백필이 같이 쓴다."""
    return [(key, storage.load_raw(store, key)) for key in storage.keys_of(store, source, dates)]


def records_of(keyed_bundles):
    """load_bundles 결과 → {경기 ID: StoredFixture}."""
    records = {}
    for key, bundle in keyed_bundles:
        for a in _attempts_in(bundle, storage.key_time(key)):
            before = records.get(a.fixture_id)
            complete_at = a.at if a.complete else None
            if before is None:
                records[a.fixture_id] = StoredFixture(a.complete, 1, a.at, a.result == SAVED, frozenset({a.result}),
                                                      a.kickoff, complete_at, (a.at,), a.complete and a.has_xg)
            else:
                # 가장 나중에 받은 다 온 응답의 xG 여부 (같은 시각이면 나중 묶음)
                newest = complete_at is not None and (before.last_complete_at is None
                                                      or complete_at >= before.last_complete_at)
                records[a.fixture_id] = StoredFixture(
                    before.complete or a.complete, before.attempts + 1, max(a.at, before.last_at),
                    before.saved or a.result == SAVED, before.results | {a.result},
                    a.kickoff or before.kickoff, _latest(before.last_complete_at, complete_at),
                    tuple(sorted(before.attempts_at + (a.at,))),
                    a.has_xg if newest else before.last_complete_has_xg)
    return records


def _latest(*times):
    present = [t for t in times if t is not None]
    return max(present) if present else None


def stored_fixture_ids(store, source=SOURCE, dates=None):
    """저장소에 이미 있는 경기 ID (DB가 아니라 원본 묶음에서 읽는다). dates를 주면 그 날짜 폴더만."""
    ids = set()
    for key in storage.keys_of(store, source, dates):
        bundle = storage.load_raw(store, key)
        ids.update(int(i) for i in (bundle.get("fixtures") or {}))
    return ids
