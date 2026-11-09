"""collect-fpl: FPL bootstrap-static(선수·부상·팀·라운드)과 fixtures를 원본 그대로 저장한다 (VPC 밖, DB 접근 없음).

collect_fpl_history가 이 두 원본(가장 최근 것)을 읽으므로 그보다 먼저 실행한다.
"""

import logging
import time
from datetime import datetime, timezone

from common import fpl, http, storage
from common.deadline import Deadline

COLLECTOR = "collect-fpl"

# 저장 source → 요청 경로
REQUESTS = (
    ("fpl-bootstrap", "/bootstrap-static/"),
    ("fpl-fixtures", "/fixtures/"),
)

log = logging.getLogger(__name__)


def handler(event, context, *, fetch=http.get_json, sleep=time.sleep, store=None, now=None):
    store = store or storage.from_env()
    saved_at = now or datetime.now(timezone.utc)
    deadline = Deadline(context)
    saved, over_time = [], []
    with storage.reserve(store, [storage.raw_key(source, saved_at) for source, _ in REQUESTS]):
        for i, (source, path) in enumerate(REQUESTS):
            interval = fpl.MIN_INTERVAL_SECONDS if i > 0 else 0
            # 다음 호출 뒤 저장할 시간이 없으면 남은 source는 받지 않는다 (common/deadline.py)
            if over_time or not deadline.allows(interval):
                over_time.append(source)
                continue
            if i > 0:
                sleep(interval)
            payload = fetch(fpl.url(path), fpl.HEADERS)
            key = storage.save_raw(store, source, payload, saved_at)
            log.info("Saved %s to %s", source, key)
            saved.append({"source": source, "key": key})
    if over_time:
        log.error("collect-fpl ran out of Lambda time; not fetched: %s", over_time)
    return {"collector": COLLECTOR, "status": "failed" if over_time else "success", "saved": saved,
            "skipped": {"overTime": over_time} if over_time else {}}
