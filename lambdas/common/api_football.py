"""API-Football 공통: 호출 설정과 원본 묶음 형식 (collect_match_stats, 수동 원본 가져오기, load_to_rds가 같이 쓴다).

무료 플랜(11-08 확인): 하루 100회(UTC 00:00 초기화), season=·ids= 조회 막힘, 날짜 조회는 UTC 어제·오늘·내일만,
경기 ID 조회(/fixtures?id=)는 지난 경기도 된다. 경기 ID 조회 한 번에 경기 정보·통계·라인업이 모두 들어 있다.

원본 묶음(source api-football-fixtures) 형식:
    {"fixtures": {"<경기 ID>": <GET /fixtures?id= 응답 전체: {"get", "parameters", "errors", "results", "response": [...]}>},
     "dateQueries": {"YYYY-MM-DD": [EPL 경기 {id, status, home, away, kickoff}]},   (수집 함수만, 찾는 데 쓴 요약)
     "importedFrom": "..."}                                                      (수동 원본 가져오기만)
"""

from common import storage

BASE_URL = "https://v3.football.api-sports.io"
KEY_HEADER = "x-apisports-key"
EPL_LEAGUE_ID = 39
FINISHED = frozenset({"FT", "AET", "PEN"})
SOURCE = "api-football-fixtures"
# 무료 플랜 분당 호출 제한을 넘지 않게 (football-data와 같은 간격)
MIN_INTERVAL_SECONDS = 6.5


class ApiFootballError(Exception):
    pass


def url(path):
    return BASE_URL + path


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


def stored_fixture_ids(store):
    """저장소에 이미 있는 경기 ID (DB가 아니라 원본 묶음에서 읽는다)."""
    ids = set()
    for key in storage.keys_of(store, SOURCE):
        bundle = storage.load_raw(store, key)
        ids.update(int(i) for i in (bundle.get("fixtures") or {}))
    return ids
