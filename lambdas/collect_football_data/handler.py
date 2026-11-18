"""collect-football-data: football-data.org 시즌 전체 경기와 순위를 원본 그대로 저장한다 (VPC 밖, DB 접근 없음).

PLAN 9절: 대회 단위 목록 조회(시즌 전체 1회)를 우선하고, 분당 10회 제한이라 호출 사이를 6초 이상 둔다.
득점 순위(scorers)는 넣을 테이블이 없어 받지 않는다(선수 순위는 FPL).

event: {"season": 2026} (생략하면 DEFAULT_SEASON)

호출이 실패하면(HTTP 오류·연결·응답 형식, common/http.FetchError) 예외 대신 그 source를 결과의 failed에 남긴다.
HTTP 401·403·429(키, 플랜·시즌 제한, 분당 한도)면 다음 호출도 실패하므로 남은 source는 부르지 않는다(skipped.afterStop).
그 밖의 실패면 다음 source를 받는다. 실패·멈춤·시간 부족이 있으면 status failed와 ERROR 로그 한 줄.
잘못된 event·키 없음·같은 분의 두 번째 실행·저장 실패는 지금처럼 예외다(런북 실패 연습 1번이 기댄다).
"""

import logging
import time
from datetime import datetime, timezone

from common import config, http, storage
from common.deadline import Deadline, save_margin_seconds

COLLECTOR = "collect-football-data"
BASE_URL = "https://api.football-data.org/v4"
DEFAULT_SEASON = 2026
MIN_INTERVAL_SECONDS = 6.5
# 이 상태면 남은 호출도 실패한다 (API-Football의 규칙과 같은 값이지만 업체가 달라 따로 둔다)
STOP_STATUSES = frozenset({401, 403, 429})

# 저장 source → 요청 경로
REQUESTS = (
    ("football-data-matches", "/competitions/PL/matches?season={season}"),
    ("football-data-standings", "/competitions/PL/standings?season={season}"),
)

log = logging.getLogger(__name__)


def parse_season(event):
    season = (event or {}).get("season", DEFAULT_SEASON)
    if isinstance(season, bool) or not isinstance(season, (int, str)) or not str(season).isdigit():
        raise ValueError("season must be a year such as 2026")
    season = int(season)
    if not 2000 <= season <= 2100:
        raise ValueError("season must be a year such as 2026")
    return season


def handler(event, context, *, fetch=http.get_json, sleep=time.sleep, store=None, now=None):
    season = parse_season(event)
    token = config.secret("FOOTBALL_DATA_TOKEN")
    store = store or storage.from_env()
    saved_at = now or datetime.now(timezone.utc)
    # 원본 두 종류라 자리 파일도 2개: 마지막 호출 뒤 지우기가 한 번 더 있다 (common/deadline.py)
    deadline = Deadline(context, save_margin_seconds(len(REQUESTS)))
    saved, over_time, failed, after_stop = [], [], [], []
    stopped = False
    with storage.reserve(store, [storage.raw_key(source, saved_at) for source, _ in REQUESTS]):
        for i, (source, path) in enumerate(REQUESTS):
            interval = MIN_INTERVAL_SECONDS if i > 0 else 0
            if stopped:
                after_stop.append(source)
                continue
            # 다음 호출 뒤 저장할 시간이 없으면 남은 source는 받지 않는다 (common/deadline.py)
            if over_time or not deadline.allows(interval):
                over_time.append(source)
                continue
            if i > 0:
                sleep(interval)
            try:
                payload = fetch(BASE_URL + path.format(season=season), {"X-Auth-Token": token})
            except http.FetchError as e:
                failed.append({"source": source, "error": http.failure_text(e)})
                stopped = getattr(e, "status", None) in STOP_STATUSES
                continue
            key = storage.save_raw(store, source, payload, saved_at)
            log.info("Saved %s (season %d) to %s", source, season, key)
            saved.append({"source": source, "key": key})
    skipped = {k: v for k, v in {"overTime": over_time, "afterStop": after_stop}.items() if v}
    status = "failed" if failed or over_time else "success"
    if status == "failed":
        log.error("collect-football-data failed: %s; skipped %s; saved %s", failed, skipped,
                  [s["source"] for s in saved])
    return {"collector": COLLECTOR, "status": status, "season": season, "saved": saved, "failed": failed,
            "skipped": skipped}
