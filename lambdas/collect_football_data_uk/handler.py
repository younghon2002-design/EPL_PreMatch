"""collect-football-data-uk: football-data.co.uk 이번 시즌 EPL CSV(E0.csv)를 받은 그대로 저장한다 (VPC 밖, DB 접근 없음).

결과·배당·경기별 xG(HxG·AxG)가 들어 있다. CSV라 원본 키의 확장자만 .csv다: raw/football-data-uk-e0/{날짜}/{HHmm}.csv

event: {"season": "2627"} (생략하면 DEFAULT_SEASON, 시즌 시작·끝 연도의 뒤 두 자리)
       {"mode": "history"}  과거 15시즌(HISTORY_SEASONS, 2011/12~2025/26)을 받아 JSON 묶음 하나로 저장한다 (Elo 기준선, 6단계)
                            raw/football-data-uk-history/{날짜}/{HHmm}.json. 원본 키가 분 단위라 시즌마다 따로 저장하면
                            키가 겹치고, 적재(pending)는 스냅숏 원본의 최신 하나만 고르므로 15시즌을 한 원본에 담는다.
                            묶음: {"fetchedAt", "files": [{season, url, bytes, sha256(받은 바이트), encoding, text}]}.
                            UTF-8로 안 읽히는 파일은 latin-1로 풀어 넣는다(바이트 하나 = 글자 하나라 원래 바이트로 되돌릴 수 있다).
                            한 시즌이라도 받지 못하면(호출 실패·빈 CSV·시간 부족) 저장하지 않고 status failed와 ERROR 한 줄.

호출이 실패하거나(HTTP 오류·연결, common/http.FetchError) 빈 CSV가 오면 예외 대신 status failed(key None)와 ERROR 로그 한 줄.
잘못된 event·같은 분의 두 번째 실행·저장 실패는 지금처럼 예외다.
"""

import hashlib
import logging
import re
from datetime import datetime, timezone

from common import http, storage
from common.deadline import Deadline

COLLECTOR = "collect-football-data-uk"
SOURCE = "football-data-uk-e0"
DEFAULT_SEASON = "2627"
HISTORY_SOURCE = "football-data-uk-history"
HISTORY_SEASONS = tuple(f"{y % 100:02d}{(y + 1) % 100:02d}" for y in range(2011, 2026))  # "1112" … "2526"
MODES = ("history",)
# www 주소는 이 주소로 302 리디렉션된다(11-10 확인). 리디렉션은 따라가지 않으므로 대상 주소를 바로 쓴다 (README 운영 메모)
URL = "https://football-data.co.uk/mmz4281/{season}/E0.csv"
USER_AGENT = "EPL-PreMatch-student-project"

log = logging.getLogger(__name__)


def handler(event, context, *, fetch=http.get_bytes, store=None, now=None):
    mode = (event or {}).get("mode")
    if mode is not None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        if "season" in event:
            raise ValueError('mode "history" takes no season (it always fetches HISTORY_SEASONS)')
        return collect_history(context, fetch, store, now)
    season = str((event or {}).get("season", DEFAULT_SEASON))
    if not re.fullmatch(r"\d{4}", season):
        raise ValueError('season must look like "2627"')
    store = store or storage.from_env()
    at = now or datetime.now(timezone.utc)
    deadline = Deadline(context)
    with storage.reserve(store, [storage.raw_key(SOURCE, at, "csv")]):
        # 호출 뒤 저장할 시간이 없으면 부르지 않는다 (common/deadline.py)
        if not deadline.allows(0):
            log.error("collect-football-data-uk has too little Lambda time left (%.1fs); not fetched",
                      deadline.remaining_seconds())
            return {"collector": COLLECTOR, "status": "failed", "season": season, "key": None, "bytes": 0,
                    "failed": [], "skipped": {"overTime": [SOURCE]}}
        error = None
        try:
            body = fetch(URL.format(season=season), {"User-Agent": USER_AGENT})
        except http.FetchError as e:
            error = http.failure_text(e)
        else:
            if not body:
                error = "empty CSV"
        if error is not None:
            log.error("collect-football-data-uk failed: %s", error)
            return {"collector": COLLECTOR, "status": "failed", "season": season, "key": None, "bytes": 0,
                    "failed": [{"source": SOURCE, "error": error}], "skipped": {}}
        key = storage.save_raw_bytes(store, SOURCE, body, "csv", at)
    log.info("Saved %s (%d bytes) to %s", SOURCE, len(body), key)
    return {"collector": COLLECTOR, "status": "success", "season": season, "key": key, "bytes": len(body),
            "failed": [], "skipped": {}}


def history_file(season, url, body):
    """받은 CSV 바이트 하나 → 묶음의 files 항목."""
    try:
        text, encoding = body.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        text, encoding = body.decode("latin-1"), "latin-1"
    return {"season": season, "url": url, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
            "encoding": encoding, "text": text}


def _history_failed(failed, skipped):
    return {"collector": COLLECTOR, "status": "failed", "mode": "history", "seasons": 0, "key": None, "bytes": 0,
            "failed": failed, "skipped": skipped}


def collect_history(context, fetch, store, now):
    """과거 15시즌을 모두 받으면 묶음 하나를 저장한다. 하나라도 못 받으면 저장하지 않는다(모양은 이 모듈 맨 위)."""
    store = store or storage.from_env()
    at = now or datetime.now(timezone.utc)
    deadline = Deadline(context)
    files = []
    with storage.reserve(store, [storage.raw_key(HISTORY_SOURCE, at, "json")]):
        for i, season in enumerate(HISTORY_SEASONS):
            if not deadline.allows(0):
                log.error("collect-football-data-uk history has too little Lambda time left (%.1fs) after %d of %d "
                          "seasons; nothing saved", deadline.remaining_seconds(), i, len(HISTORY_SEASONS))
                return _history_failed([], {"overTime": list(HISTORY_SEASONS[i:])})
            url = URL.format(season=season)
            error = None
            try:
                body = fetch(url, {"User-Agent": USER_AGENT})
            except http.FetchError as e:
                error = http.failure_text(e)
            else:
                if not body:
                    error = "empty CSV"
            if error is not None:
                log.error("collect-football-data-uk history failed at season %s: %s; nothing saved", season, error)
                return _history_failed([{"source": HISTORY_SOURCE, "season": season, "error": error}], {})
            files.append(history_file(season, url, body))
        key = storage.save_raw(store, HISTORY_SOURCE, {"fetchedAt": at.isoformat(), "files": files}, at)
    total = sum(f["bytes"] for f in files)
    log.info("Saved %s (%d seasons, %d bytes of CSV) to %s", HISTORY_SOURCE, len(files), total, key)
    return {"collector": COLLECTOR, "status": "success", "mode": "history", "seasons": len(files), "key": key,
            "bytes": total, "failed": [], "skipped": {}}
