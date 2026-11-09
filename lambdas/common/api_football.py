"""API-Football 공통: 호출 설정과 원본 묶음 형식 (collect_match_stats, collect_lineups, 수동 원본 가져오기, load_to_rds).

무료 플랜(11-08 확인): 하루 100회(UTC 00:00 초기화), season=·ids= 조회 막힘, 날짜 조회는 UTC 어제·오늘·내일만,
경기 ID 조회(/fixtures?id=)는 지난 경기도 된다. 경기 ID 조회 한 번에 경기 정보·통계·라인업이 모두 들어 있다.
킥오프 전에는 lineups가 []이다가 발표되면 경기 후와 같은 모양(formation, startXI의 pos·grid)으로 온다(11-09 확인:
킥오프 54분 전 [], 15분 전 두 팀 11명씩). 날짜 조회 응답에는 lineups가 없다.

원본 묶음 api-football-fixtures (collect_match_stats, 끝난 경기):
    {"fixtures": {"<경기 ID>": <GET /fixtures?id= 응답 전체: {"get", "parameters", "errors", "results", "response": [...]}>},
     "fetchedAt": {"<경기 ID>": ISO 시각},                                       (수동 원본 가져오기만)
     "dateQueries": {"YYYY-MM-DD": [EPL 경기 {id, status, kickoff, home, away}]}, (수집 함수만, 찾는 데 쓴 요약)
     "importedFrom": "..."}                                                      (수동 원본 가져오기만)

원본 묶음 api-football-lineups (collect_lineups, 킥오프 전 공식 선발):
    {"fixtures": {...}, "fetchedAt": {...}                  위와 같은 모양. 두 팀 선발 11명씩이 다 있는 경기만
     "dateQueries": {...}, "dateQueriedAt": {"YYYY-MM-DD": ISO 시각}     이번 실행에서 새로 부른 날짜 조회만
     "fixtureUpdates": {"<경기 ID>": {id, status, kickoff, home, away, at}}}
                                       경기 ID 응답이 날짜 조회와 달랐던 경기(연기·킥오프 변경)의 최신 상태
"""

from datetime import datetime

from common import storage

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


class ApiFootballError(Exception):
    pass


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
    """수집 함수의 API-Football 호출: 호출 간격, 호출 수, 남은 하루 호출 수에 따른 상한.

    fetch(url, headers)는 (JSON, 응답 헤더)를 돌려준다(http.get_json_with_headers). 남은 하루 호출 수는 응답마다
    헤더로 갱신하고, 그 수가 이번 실행의 limit보다 적으면 그만큼만 쓴다(첫 응답 전에는 모른다).
    """

    def __init__(self, fetch, sleep, headers, limit):
        self.fetch, self.sleep, self.headers, self.limit = fetch, sleep, headers, limit
        self.calls = 0
        self.quota = quota_of({})

    def budget(self):
        """이번 실행에서 더 부를 수 있는 호출 수."""
        left = self.limit - self.calls
        if self.quota["dayRemaining"] is not None:
            left = min(left, self.quota["dayRemaining"])
        return max(left, 0)

    def skip_reason(self):
        """budget이 0일 때 남은 경기를 건너뛰는 이유."""
        return "overLimit" if self.calls >= self.limit else "overQuota"

    def get(self, path, what):
        if self.calls > 0:
            self.sleep(MIN_INTERVAL_SECONDS)
        self.calls += 1
        body, response_headers = self.fetch(url(path), self.headers)
        latest = quota_of(response_headers)
        self.quota = {k: v if v is not None else self.quota[k] for k, v in latest.items()}
        return check(body, what)


def check(body, what):
    """API-Football은 플랜 제한·잘못된 요청도 HTTP 200에 errors로 알려준다."""
    if not isinstance(body, dict) or "response" not in body:
        raise ApiFootballError(f"{what}: unexpected body")
    errors = body.get("errors")
    if errors:
        raise ApiFootballError(f"{what}: {errors}")
    return body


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


def stored_fixture_ids(store, source=SOURCE, dates=None):
    """저장소에 이미 있는 경기 ID (DB가 아니라 원본 묶음에서 읽는다). dates를 주면 그 날짜 폴더만."""
    ids = set()
    for key in storage.keys_of(store, source, dates):
        bundle = storage.load_raw(store, key)
        ids.update(int(i) for i in (bundle.get("fixtures") or {}))
    return ids
