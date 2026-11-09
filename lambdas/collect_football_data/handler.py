"""collect-football-data: football-data.org 시즌 전체 경기와 순위를 원본 그대로 저장한다 (VPC 밖, DB 접근 없음).

PLAN 9절: 대회 단위 목록 조회(시즌 전체 1회)를 우선하고, 분당 10회 제한이라 호출 사이를 6초 이상 둔다.
득점 순위(scorers)는 넣을 테이블이 없어 받지 않는다(선수 순위는 FPL).

event: {"season": 2026} (생략하면 DEFAULT_SEASON)
"""

import logging
import time
from datetime import datetime, timezone

from common import config, http, storage
from common.deadline import Deadline

COLLECTOR = "collect-football-data"
BASE_URL = "https://api.football-data.org/v4"
DEFAULT_SEASON = 2026
MIN_INTERVAL_SECONDS = 6.5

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
    token = config.require("FOOTBALL_DATA_TOKEN")
    store = store or storage.from_env()
    saved_at = now or datetime.now(timezone.utc)
    deadline = Deadline(context)
    saved, over_time = [], []
    with storage.reserve(store, [storage.raw_key(source, saved_at) for source, _ in REQUESTS]):
        for i, (source, path) in enumerate(REQUESTS):
            interval = MIN_INTERVAL_SECONDS if i > 0 else 0
            # 다음 호출 뒤 저장할 시간이 없으면 남은 source는 받지 않는다 (common/deadline.py)
            if over_time or not deadline.allows(interval):
                over_time.append(source)
                continue
            if i > 0:
                sleep(interval)
            payload = fetch(BASE_URL + path.format(season=season), {"X-Auth-Token": token})
            key = storage.save_raw(store, source, payload, saved_at)
            log.info("Saved %s (season %d) to %s", source, season, key)
            saved.append({"source": source, "key": key})
    if over_time:
        log.error("collect-football-data ran out of Lambda time; not fetched: %s", over_time)
    return {"collector": COLLECTOR, "status": "failed" if over_time else "success", "season": season,
            "saved": saved, "skipped": {"overTime": over_time} if over_time else {}}
